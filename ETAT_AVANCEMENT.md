# État d'avancement — Geopol Analytics

Mémoire de travail entre les sessions : ce qui est livré, ce qui reste à contrôler, à décider ou à faire.
**Mis à jour le 15/12/2026** : nuit de mise en veille du 14 au 15/12, avec V1 réussie et l'export E1 déposé sur la
branche de données (addendum 145, § 15). Mise à jour du 12/12 : #258 fusionnée (correction du calcul horaire des risques des matériaux),
déploiement le 13/12 ; relevés A9 à A14 et ajouts à la sauvegarde X1 (addendum 145) ; procédure de redémarrage
(`Flask/modules/backup/PROCEDURE_REDEMARRAGE.md`) ; plan de veille et ses commandes (§ 5 et § 6).

- **Détail et preuves** : l'audit, `Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md`. Ses addenda sont numérotés ; les
  derniers sont les 134 à 144.
- **Règles du projet** : `REGLES_DU_PROJET.md`. Elles l'emportent sur ce fichier.
- **Branche de travail** : `dev/zen-gates-ocg1lj`, repartie de `main` après la fusion de la #258
  (`62ae81b`). Tout ce qui est dit livré ici est dans `main`, sauf cette mise à jour (A13, A14, X1, procédure de
  redémarrage), poussée sur la branche, sans PR.
- **Mise à jour** : à chaque étape. Une case cochée ne s'efface pas : la ligne passe dans « fait », avec sa date.

---

## 1. Calendrier

| Date | Action | Commande |
|---|---|---|
| ~~03/12~~ 02/12 au soir | ✅ Contrôle du livre « secteurs » après ses premiers pas (§ 2.2) | A1 (§ 6) |
| ✅ 03/12, 01:00 CET | #248 fusionnée (correction 137 et ce fichier) | — |
| ✅ 03/12 | #248 déployée à 15:15:45 CET (`20261203-151545`) ; A3 lancée à 20:00 CET : le plus haut ne s'attribue pas au défaut, remise non appliquée (addendum 139) | A3, A4 (aperçu) |
| ✅ 03/12, 23:30 CET | #249 fusionnée et déployée (`20261203-233034`) : ACWI dans la requête horaire du cache ; paniers selon la volatilité et coût de 100 points sous 1 $ (addendum 139) | — |
| ✅ 04/12, 21:30 CET | Contrôle A1 : ACWI coté pendant la séance (cours `live` du 04/12) ; trois déclencheurs (défense 0,88 puis 0 ; semi-conducteurs −0,39) ; valeur 100 640 (addendum 139, § 7) | A1 |
| ✅ 04/12 | Exports du 04/12 analysés (addendum 140) : effets des #248 et #249 mesurés ; déclencheur −327 net contre « sans déclencheur » sur deux séances ; défaut probable des sorties v1/v2 au cours de la veille | — |
| ✅ 05/12, nuit | Relevé A5 : 11 sorties v1/v2 sur 49, place ouverte, au cours de la veille (addendum 140, § 5) ; correction de `position_price` proposée, à décider (deux moteurs) | A5 |
| ✅ 05/12, 01:21 CET | #250 fusionnée et déployée (`20261205-012147`) : sorties v1/v2, place ouverte, au cours du jour seulement ; bascule des deux moteurs inscrite au tableau (addendum 140, § 6) | — |
| ✅ 05/12, 23:51 CET | #251 fusionnée et déployée (`20261205-235122`) : rendements et VIX observés, jamais négociés ; bascule des deux moteurs inscrite au tableau (addendum 142, § 6). A6 le 06/12 : aucune position, aucun ordre, aucune décision sur eux | A6 |
| ✅ 06/12 au soir | Commande A7 : calcul horaire des risques matériaux tué par sa limite de temps, 7 passages sur 15 (addendum 144, § 4) | A7 |
| ✅ 06/12 au soir | Commande A8 : pas de trou du gallium le 06/12 ; calculs d'environ 260 s (région Amériques) | A8 |
| ✅ 06/12, 22:28 CET | #252 fusionnée et déployée (`20261206-222849`) : risques des matériaux datés, lus jusqu'à 3 h ; collecte qui s'arrête proprement ; bascule des deux moteurs inscrite au tableau (addendum 144, § 6) | — |
| ✅ 07/12, vers 16:30 | Commande A9 : correction en service, mais lenteur croissante du calcul horaire (addendum 144, § 7) | A9 |
| ✅ 07/12 au soir | A6 après la séance : aucune décision, ouverture ni refus sur `^TNX` et `^VIX` (addendum 142, § 6) | A6 |
| ✅ 07/12, 18:26 CET | #253 fusionnée et déployée (`20261207-182637`) : étapes bornées à 60 s, données du matériau une fois ; premier A9 : plus de blocage ni d'arrêt forcé, médias et gouvernance les étapes lentes (addendum 144, § 9) | A9 |
| ✅ 07/12, 22:49 CET | #254 fusionnée et déployée (`20261207-224949`) : signal médias une fois par matériau ; bascule des deux moteurs inscrite au tableau (addendum 144, § 10) | — |
| ✅ 11/12 (chantier satellite, autre conversation) | #255 (02:07:42 CET) et #256 (16:16:32 CET) déployées : entrées des deux moteurs modifiées (thermique d'OMEGA, ports, brief DS_Agent) ; bascules reportées au tableau de l'audit le 12/12 ; S37 à dater à la première valeur de `ports_congestion` | — |
| ✅ 12/12 | A9, nouvelle version : la #254 divise par deux la durée médiane d'un passage (921 → 472–541 s), médias jamais recalculés ; mais 16 passages sur 105 incomplets (13 arrêtés au budget, 3 tués), chacun ou presque par un seul calcul de 360 à 1 103 s, hors des bornes de la #253 (addendum 145, § 1 et 2) | A9 |
| ✅ 12/12 | A5, nouvelle version : après la #250, 7 sorties place ouverte, aucune au cours de la veille ; avant, les 14 cas du 05/12 (addendum 145, § 3) | A5 |
| ✅ 12/12, 01:47 | A10 : délai de yfinance annoncé puis attente de l'appel bloqué (5 à 16 min), limite souple avalée par le connecteur (silicium, 11/12), mémoire saturée (swap jusqu'à 823 pages/s, trois arrêts du noyau le 08/12) ; un quatrième défaut trouvé en relisant : cours gardés sans date tant que vit le processus (addendum 145, § 7) | A10 |
| ✅ 12/12, 02:55 CET | #258 fusionnée (`62ae81b`) : délai de yfinance tenu, calcul borné à 180 s et limite souple arrêtée proprement, cours d'une heure ; CI verte, suite locale 5 352 réussis (addendum 145, §§ 8 et 11) | — |
| ✅ 12/12, vers 02:10 | A11 : chaque passage horaire dans un processus neuf, cours jamais réutilisés d'un passage à l'autre (mon hypothèse démentie) ; A12 : sauvegarde hors serveur en service, dernier passage réussi le 11/12, Google Drive 5,6 Gio libres (addendum 145, § 9) | A11, A12 |
| ✅ 12/12, vers 02:20–02:28 | A13 (services, ordre, versions), A14 (ce que la sauvegarde ne contenait pas), X1 (22 chemins ajoutés à la sauvegarde, environ 1,4 Go ; premier envoi la nuit suivante) ; procédure de redémarrage écrite (addendum 145, § 11) | A13, A14, X1 |
| ✅ 13/12, 17:12:14 CET | Déploiement (`20261213-171214`, cible `0473355`) : la #258 en service, avec les #259 et #260 (théorie des jeux) ; puis le 14/12 à 01:30:16 (`20261214-013016`, `8926653`) : la #261. Cibles confirmées par `meta.json` ; trois lignes de bascule inscrites au tableau (addendum 145, § 13) | — |
| ✅ 14/12, vers 02:00 | Ajouts de X1 dans la sauvegarde : instantané `config` `fddcb278` du 13/12 à 03:49:55, 1 880 fichiers des dossiers ajoutés ; Drive : 5 Go libres. `SOURCES` et `bulk_data` : X2 décidée par l'auteur, à lancer la nuit du 14 au 15/12 | — |
| ✅ 14/12, vers 01:40 | A9 : les 12 et 13/12 répètent le constat (9 arrêts au budget, un passage tué le 13/12 à 09:23) ; la #258 n'était pas en service le 13/12 à 13:20 (addendum 145, § 12) | A9 |
| 14/12 | A9 après un après-midi complet (période #258) ; A1 | A9, A1 |
| nuit du 14 au 15/12 | Mise en veille (addendum 145, §§ 14 et 15) : ✅ A9 (la #258 abandonne les calculs trop longs, mais des passages s'arrêtent encore : le processus se fige, mémoire saturée), ✅ A1, ✅ X2, ✅ E1 (15/12, 04:13 CET : `revue_tradebot_20261215-031318.tar`, 42,5 Mo, 3 morceaux, aucun échec ; déposé sur la branche de données, `df51876`), ✅ V1 (14/12 23:14 → 15/12 02:16 : vérification OK, dump PostgreSQL restauré dans une base jetable, comptes conformes) | — |
| 15/12 | Compte à rebours de la mise hors ligne à la place de l'annonce de fin du site (demande de l'auteur) : `templates/index.html`, libellés dans les cinq langues ; décompte jusqu'au début du 21/12 (heure de Paris), l'heure d'arrêt n'étant pas connue. Poussé sur la branche ; PR et déploiement à décider | — |
| 16/12 | Exports de l'auteur analysés (addendum 147). v1 et v2, positions depuis le 14/10 : aucun choix d'actif meilleur que le hasard. Le v1 (+492 net) gagne par la baisse du marché ; les pertes du v2 (−716 net) sont ses coûts (557) plus du bruit. Livre « secteurs » : 101 281 le 16/12, porté par la vente des semi-conducteurs, la défense perdante ; un seul épisode. Fusion des moteurs demandée par l'auteur : c'est le moteur unique du protocole du 06/12 ; audit fonctionnel à suivre | — |
| avant le 21/12 | **Audit fonctionnel de tout le logiciel** (demande de l'auteur du 16/12) : relevé du serveur A15, seul regard possible sur le système vivant. Inventaire et premiers constats dans `Flask/AUDIT_FONCTIONNEL_2026-12.md` | A15 |
| 17/12 | A15 reçu et lu (audit fonctionnel, § 5) : la collecte RSS n'achève aucun passage (24 sur 24 tués à 1 800 s) ; 24 workers perdus en 48 h ; `update-insee` en défaut de code ; `rag_reindex_queue` à 8,08 millions de lignes ; Redis en `allkeys-lru`. Proposition de l'auteur sur les frais rejouée (addendum 148) : moins bonne | A16 |
| 17/12 | Lots 1 et 2 de l'audit fonctionnel (décision de l'auteur) : file RAG retirée, INSEE réparé, pages « non disponible », appels rebranchés, détails des courriels réservés au super-administrateur ; collecte RSS par paquets avec budget, flux les plus anciens d'abord. PR et déploiement à décider ; contrôle A17 quelques heures après | A17 |
| 17/12 | A18 reçu et lu (audit fonctionnel, § 7) : pool de `geopol-worker` renouvelé environ 640 fois par jour (démarrage au-delà de 4 s), application recréée 174 fois par jour dans `geopol-data-worker`, tâches coupées par le redémarrage de 04:00 ; dix défauts de code. Lot 3 (décision de l'auteur) : délai de démarrage du pool à 30 s, page de comparaison de l'Archiviste, trois messages de journal faux ; les défauts qui touchent OMEGA ou le Trade-Bot attendent le redémarrage | A20 avant et après le déploiement |
| 18/12 | A19 et A20 reçus et lus (audit fonctionnel, §§ 7 et 8). A20 : la création de l'application prend 6 s en médiane dans `geopol-data-worker`, 62 s (p90 10 min) dans `geopol-worker`, plafonné à 1 500 / 2 000 Mo ; la moitié des arrêts de `geopol-worker` à la limite dure tombent pendant une création, dont 48 passages d'OMEGA en 7 jours. A22 lit les freinages de chaque service pour trancher | A22, puis A20 un jour après le déploiement |
| 18/12 | A22 reçu et lu (audit fonctionnel, § 7, B2.8) : `geopol-worker` et `geopol-data-worker` sont freinés par leur plafond de mémoire (bloqués 43 % et 68 % du temps depuis le redémarrage de 23:18 UTC) ; la machine est saturée et la somme des plafonds dépasse la mémoire physique. Lot 4 proposé : alléger le planificateur pour cinq tâches de `geopol-worker` lues seulement par les pages (§ 6) | A23 ; A22 l'après-midi ; décision de l'auteur sur le lot 4 |
| ✅ 18/12, 00:18:17 (Paris) | Lot 3 déployé (#266) ; sauvegarde du déploiement `/var/backups/geopol-deploy/20261218-001817`. Mesure « avant » : A20 du 17/12 (23:25 UTC). Mesure « après » : A20 et A22 le 19/12 l'après-midi | A20, A22 |
| 18/12 | Lot 4 (décision de l'auteur) : planificateur allégé pour cinq tâches de `geopol-worker` lues seulement par les pages (accueil toutes les 10 min, alertes, stations météo et séismes toutes les heures, Safecast toutes les 2 h) ; durées de vie des caches portées à deux intervalles plus 10 min (un passage tué vidait la carte ou la page d'accueil). OMEGA et le Trade-Bot inchangés. Proposition : le déployer après les relevés du 19/12 après-midi, pour mesurer le lot 3 seul, puis le lot 4 le 20/12 avec E1 | A20, A22, A23 |
| 18/12, soir | Lot 4 (#267) fusionné et déployé avant les relevés prévus du lot 3 seul. A20 compte désormais par période entre déploiements (dossiers de `/var/backups/geopol-deploy`) : il sépare encore « avant », « lot 3 seul » et « lots 3 et 4 ». A22 et A23 mesurent les lots 3 et 4 ensemble ; la mesure A22 du lot 3 seul se limite à celle du 17/12 (36 min après son déploiement) | A22, A20, A23 (`releves_lots3_4.sh`) |
| 18/12, soir | A20, A22, A23 reçus et lus (audit fonctionnel, § 7, B2.9). Lot 3 : aucun processus tué au démarrage le 18/12 (contre 266 à 1 901 par jour les quatre jours précédents). Cause de `geopol-worker` mesurée : un enfant chargé occupe 1,35 Go pour un plafond de 1,5 / 2 Go ; avec trois enfants, le troisième crée l'application sous freinage et ses tâches sont tuées. C1 proposée : un seul enfant (charge : environ 30 % d'un processus) | C1, décision de l'auteur |
| ✅ 19/12, 00:40:47 (Paris) | C1 appliquée : `geopol-worker` avec un seul processus enfant (vérifié). Datée dans le tableau des bascules de l'audit des données, avec les lots 1 et 2 (17/12, 03:11:02), 3 (18/12, 00:18:17) et 4 (18/12, 21:35:31) | A17, A20 (périodes), A22, A23 le 19/12 au soir |
| 19/12 | Lot 5 (décision de l'auteur ; branche `dev/zen-gates-lot5`) : indicateurs « France » sans valeurs inventées, route des séismes (date et cache vide déclarés), niveaux du journal (`print()` des tâches et cache périmé en INFO), recyclage des enfants du profil `data` au-delà de 2 Go. Laissés : `TQ:HELPER` (touche l'Oracle et l'Investo-mètre), recherche de l'Archiviste (cause non établie), tâches courtes tuées (à instrumenter) | relevés du 19/12 au soir ; dater le lot 5 au déploiement |
| 20/12 | Relevés du 20/12 (A17, A22, A20, A23) et journal de la collecte RSS lus (audit fonctionnel, B2.10 et B2.11) : lot 1 conforme ; la collecte reste tuée 10 fois sur 12, un seul paquet traité en 1 534 à 1 674 s, la limite souple avalée article par article. Lot 5 complété : échéance de 1 440 s contrôlée avant chaque article, limite souple respectée. PR du lot 5 à lancer ; au déploiement, dater le lot 5 dans le tableau des bascules (recyclage du profil `data`, échéance de la collecte) | A17 (INSEE après 19:05) ; journal de la collecte après le déploiement |
| 20/12 | Audit de l'Archiviste remis par l'auteur, vérifié dans le code (audit fonctionnel, § 9) : A1, A2, A3 et B3 faux ; B1 vrai et plus grave (le contexte temporel n'atteint ni l'Investo-mètre, ni l'Oracle, ni les rapports) ; les erreurs de recherche viennent d'OMEGA, échec avalé (R2) ; reclassification tout ou rien (R3). Corrections pour la remise en service | A24 avant l'arrêt |
| ✅ 20/12, 04:41:19 (Paris) | Lot 5 déployé (#268, dossier `20261220-044119`), daté dans le tableau des bascules. A24 reçu (audit fonctionnel, § 9) : reclassification jamais aboutie (`user_version` 0), cache des contextes temporels vide, requête des personnalités du pré-calcul en échec, plus aucune erreur de recherche d'OMEGA depuis C1. E1 fait à 03:58 UTC (45,1 Mo, empreinte vérifiée), déposé sur la branche de données. Décision de l'auteur : corriger l'Archiviste, même si les entrées du Trade-Bot changent | journal de la collecte après 06:30 ; lot 6 (Archiviste) |
| 20/12 | Lot 6 (Archiviste, décision de l'auteur) : reclassification par lots validés et reprise ; contexte temporel calculé directement par le pré-calcul, sources en échec déclarées ; requête des personnalités réparée (import et SQL) ; formateurs sans part de sentiment inventée ; limite souple remontée par la recherche plein texte ; étiquette de santé. Change les entrées d'OMEGA, de l'Investo-mètre et de l'Oracle : à dater au déploiement | L6 après le déploiement, et après le premier passage du pré-calcul |
| ✅ 20/12, 05:38:39 (Paris) | Lot 6 fusionné (#270) et déployé (dossier `20261220-053839`), daté dans le tableau des bascules ; pré-calcul lancé à la main juste après | L6 |
| 20/12 | Contrôle L6 (05:53) : pré-calcul réussi en 481 s, 31 contextes en cache, 21 000 sections reclassées sur 81 111 (fin attendue vers 18:50). Lot 6 bis : la source « social » du contexte temporel nommait des colonnes absentes de `social_posts` (échec à chaque appel depuis sa création) | PR du lot 6 bis ; L6 de nouveau après 18:50 (`user_version` 2) |
| ✅ 20/12, 06:01:32 (Paris) | Lot 6 bis fusionné (#271) et déployé (dossier `20261220-060132`), daté dans le tableau des bascules | L6 après 18:50 |
| 20/12 | Lot 7 (décision de l'auteur) : séries de presse de RESONANCE (intervalle, articles non analysés écartés), requêtes GDELT des matériaux, repli Comext, OpenSanctions déclaré non disponible, étiquette APT. Examinés et laissés : repli Eurostat des taux (moyennes mensuelles sans date), TEDRATE (aucun lecteur atteint) | L7 après le déploiement ; dater le lot 7 |
| d'ici le 21/12 | **Références pour la suite hors serveur** (demande de l'auteur du 17/12) : le comportement du système disparaît avec la machine (les données sont dans la sauvegarde). A18 journal (30 jours d'avertissements et d'erreurs) ; puis santé de chaque source et volumes quotidiens ; tailles des tables et des dossiers. Voir l'audit fonctionnel, § 4 | A18, A19, A20, A21, A22, A23 |
| 20/12 | Lot 8 (décision de l'auteur : rendre véritables les fonctions déclarées non disponibles au lot 7) : taux souverains en points datés (Bundesbank, FRED, Banque de France ; mensuels OCDE à part), successeur du TED (DCPF3M − DTB3, calage à faire sur T8), précurseurs mesurés sans entrée moteur, OpenSanctions (données publiques), menaces APT (MITRE ATT&CK), océan (NDBC), texte vide non analysé. T8 envoyée (essais du serveur) | T8 ; calage du TED (fait : 0,35 / 0,86 / 1,90) ; PR des lots 7 et 8 ; L8 après le déploiement ; dater les lots 7 et 8 |
| 20/12 au soir, dernier soir avant l'arrêt | Proposition : relancer E1 pour les derniers jours ; pause datée dans l'audit (heure d'arrêt, dernier état des trois livres) | E1, A1 |
| cette semaine | Plan de veille : commandes de sauvegarde et procédure de redémarrage (§ 5) ; note sur « qui fixe le sens » (§ 2.3) | — |
| à caler | Séance de correction des défauts (§ 2.4) | — |
| 04/12 | Relevé du protocole du « canard boiteux » (addendum 88) ; relance de l'étude d'événements sur la défense américaine (addendum 85) | celles des addenda 85 et 88 |
| 08/12 | Point d'étape des signaux faibles : une fois **avant 12:00 UTC**, pour observer enfin la règle du jour en cours pendant la matinée ; une fois en fin de journée. Revoir alors l'événement `med.tone` tensions États-Unis du 20/11 (addendum 137) | A2 (§ 6) |
| 09/12, 15:30 CET | Deuxième rotation hebdomadaire du livre « secteurs » (premier scan après l'ouverture de New York) | A1 |
| 11/12 | Relevé du « canard boiteux » (fin du financement) | addendum 88 |
| avant le 15/12 | Plan de veille (§ 5) | — |
| ~~15/12~~ ~~17 ou 18/12~~ **21/12** | **Expiration du serveur**, date confirmée par l'auteur le 15/12 auprès de l'hébergeur (heure non connue). Ensuite, travail hors serveur, sur les exports seulement | — |
| à la réactivation | Début de la validation prospective du livre « secteurs » (26 semaines) | protocole, S6 |

---

## 2. Trade-Bot

### 2.1 Ce que la revue a établi (addenda 134 et 135)

- **Mesure relative.** On compare chaque actif à la moyenne de ses pairs du domaine, aux mêmes dates. Le témoin
  « toujours acheter » place le hasard vers 52 %.
- **Aucune lecture ne bat le hasard en relatif** : ni OMEGA, ni les tables du v2, ni les paris enregistrés du v1 et du
  v2, à 3 séances, à 5 ou à h*.
- **D'où venait la réussite brute** (OMEGA 63 %, paris du v2 61 %) : de la part de ventes (72 à 98 %), dans un marché en
  baisse. Les deux moteurs font un seul pari d'ensemble, « la tension fait baisser ».
- **Classement relatif d'OMEGA** (`Flask/modules/tradebot/protocols/relative_ranking_omega.md`, protocole fixé avant
  calcul) : critère atteint. IC +0,118, p = 0,0044, net +0,39 % par fenêtre. Relu sans `^TNX`, compté à tort parmi les
  actions (addendum 142) : IC +0,112, p = 0,0066, +0,132 entre secteurs ; conclusions inchangées.
- **Mais l'information est entre secteurs** (IC +0,145), pas à l'intérieur d'un secteur (+0,018). Elle repose surtout
  sur deux paris persistants : la défense contre les semi-conducteurs. La preuve est faible : elle vaut environ deux bons
  paris sectoriels sur un mois.

### 2.2 Livre « secteurs » : déployé en mode fantôme (addendum 136, #247)

**Protocole** : `Flask/modules/tradebot/protocols/sector_rotation_omega.md` (S1 à S8). Décisions de l'auteur du
02/12/2026, avec deux corrections datées, faites avant toute donnée de validation (couverture ACWI ; concentration et
ajustements).

| Règle | Contenu |
|---|---|
| Paniers | Secteurs du registre comptant au moins 3 actions, à poids égal ; un ETF de secteur compte pour une valeur |
| Note d'un secteur | Moyenne des notes d'OMEGA, direction « intelligence », de ses actions |
| Mise | Égale à la note ; un secteur noté 0 n'a aucune position |
| Couverture | Exposition nette couverte par ACWI ; exposition brute égale au capital, sans levier |
| Rythme | Rotation tous les 5 jours de séance, et déclencheur à 0,25 entre deux rotations |
| Registre | Seul l'écart à la cible se négocie (coûts c1), emprunt sur les ventes |
| Exécution | Au cours du moment si la place est ouverte et que le cours est de la séance en cours ; sinon à l'ouverture suivante |
| Disjoncteur | 10 % ; pause de 24 h ; reprise à la valeur du moment |
| Validation | Prospective, 26 semaines après la réactivation ; permutation des secteurs (5 000 tirages, graine 20261202) ; critère p < 0,05 et net positif ; le livre sans déclencheur est publié à titre descriptif |

**Code** :

| Fichier | Rôle | Tests |
|---|---|---|
| `Flask/modules/tradebot/sector_book.py` | Décisions : notes, rotation, déclencheur, absence de levier | 10 |
| `Flask/modules/tradebot/sector_live.py` | Registre en valeur, exécution, disjoncteur | 8 |
| `Flask/modules/tradebot/sector_book_replay.py` | Rejeu de développement sur l'export, sans valeur de preuve | 4 |
| `Flask/tasks/tradebot_sector_tasks.py` | Tâche `geopol.tradebot.sector_step`, lancée par le scan périodique (toutes les 30 min) après le carnet v2 | 5 |

**En production** :
- l'état est dans la table `tradebot_sector_book` (une ligne, id 1) ;
- le journal est dans `tradebot_audit_log`, événements `shadow_sector_*` ;
- la courbe de valeur est `tradebot:portfolio:sectors:equity_history` ;
- la méthodologie en parle en §6.10, avec une ligne au Journal du 2026-12-02.

Pour les livres v1 et v2, rien ne change : ni leurs entrées, ni leur comptabilité.

**Déploiement** : fusion le 02/12/2026 à 02:30:17 CET, déploiement à 02:30:26 CET (dossier
`/var/backups/geopol-deploy/20261202-023026/`).

Contrôle de l'auteur juste après :
- table présente, aucun état, journal et courbe vides ;
- ACWI absent du cache des cours, ce qui est attendu : ce n'est pas un actif suivi, il se réévalue à sa clôture archivée.

Les semaines jusqu'au 15/12 contrôlent la mécanique ; elles ne comptent pas pour la validation.

**Contrôle du 02/12 au soir** (commande A1, état de 22:00:17 CET ; détail à l'addendum 137) :
- [x] un état enregistré ;
- [x] la rotation `weekly` au scan de 03:00:19 CET :
  - défense +0,95, semi-conducteurs −0,83, agriculture +0,14, métaux +0,02, les autres à 0 ;
  - poids contrôlés à la main ;
- [x] 30 ordres différés, puis 30 exécutions dans la journée, et 2 exécutions au cours du moment ;
- [x] ACWI parmi les positions (−0,13 du capital) ;
- [x] la courbe de valeur ;
- [x] aucun `shadow_sector_unpriced`.

Valeur 99 952,22 : brut +104,80, frais −150,03, emprunt −2,56. Plus haut 100 690,97.

**Défaut trouvé en lisant ce contrôle** (addendum 137 ; correction fusionnée par la #248, déploiement le 03/12 au matin) : une position
exécutée à l'ouverture pouvait être réévaluée à la clôture de la veille. C'est sûr pour ACWI, réévalué à l'archive écrite
la nuit seulement ; c'est possible pour les autres positions, selon le moment où le cache est rafraîchi. Le plus haut du
02/12 peut en venir : la commande A3 le mesure.

**Premier jour mesuré** (A3, addendum 139) :
- la correction de la #248 est en service ;
- le plus haut du 02/12 ne s'attribue pas au défaut ;
- un déclencheur sur la défense (note de 0,95 à environ 0,11) a réduit la défense à l'ouverture du 03/12, et la
  couverture est passée à l'achat d'ACWI (+24,6 % du capital).

Valeur le 03/12 à 19:00 UTC : 98 959,95 (−1,04 %).

Limites relevées, corrigées sur la branche (décisions de l'auteur) :
- ACWI sans cours pendant la séance : il passe dans la requête horaire du cache ;
- valeurs minuscules dans les paniers (SEED, SPAUF) : parts selon la volatilité, et coût de 100 points sous 1 $.

**À surveiller le 09/12** : la rotation tombe au scan de l'ouverture. Si le cache n'a pas encore le cours de la séance,
les ordres attendent l'ouverture du lendemain, comme le veut la règle d'exécution.

**Si aucun état n'est enregistré** :
`journalctl -u geopol-tradebot-worker --since "02:30" | grep -iE "sector|SECTEURS|unregistered"`. On y cherche une tâche
non enregistrée par le worker ou une erreur du pas.

### 2.3 Décisions de l'auteur (nuit du 02 au 03/12/2026, addendum 138) et questions encore ouvertes

1. **Plus haut du livre « secteurs »** : remise prévue si A3 l'attribuait au défaut de marquage. A3 ne l'attribue
   pas, et la valeur l'a dépassé le 04/12 (100 989,58) : sans objet, la remise n'est pas appliquée (addendum 139).
2. **Disjoncteur des livres v1 et v2** (`risk_manager.check_circuit_breaker`) : vu ; à traiter en fin de période si le
   temps le permet.
   - Le défaut : le plus-haut n'est jamais remis à la valeur du moment, si bien qu'après la pause de 24 h le disjoncteur
     se réarme au scan suivant.
   - C'est un défaut de logique, sans rapport avec les quotas d'API.
   - La correction change le fonctionnement des deux moteurs pendant la période fantôme : elle se date dans l'audit et
     s'applique aux deux.
3. **Critère du bulletin d'OMEGA** (protocole du 14/10) : à étudier ensemble. Il ne neutralise pas la tendance des
   cours ; le changer, c'est écrire un nouveau protocole, daté.
4. **Questions de la revue** :
   - [x] **Pari d'ensemble** : il se mesure à part. Hypothèse de l'auteur, à critiquer ensemble : la tension provoque de
     fortes baisses sectorielles, pas nécessairement d'ensemble ; une baisse d'ensemble relève d'un retournement, d'un
     changement de régime de crise ou d'une recherche de couverture. Piste : un pari distinct sur la direction d'ACWI.
     Un protocole s'écrit d'abord.
   - [x] **Mesure relative** : c'est l'étalon par défaut, pour le bulletin et pour les statistiques de production.
   - [x] **Avance ou retard** : la question porte sur l'inertie et ses conséquences sectorielles. Par causalité, une
     lecture en avance peut annoncer un mouvement ou décrire celui qui vient d'avoir lieu. On la mesure par secteur et
     par horizon.
   - [x] **Qui fixe le sens, et le sort des tables du v2** : note du 05/12
     (`Flask/modules/tradebot/protocols/note_qui_fixe_le_sens.md`). Q1 à Q6 décidées le 05/12, selon les
     recommandations (addendum 142, § 1) : sens par OMEGA « intelligence », pari relatif entre secteurs couvert par ACWI,
     tables en observation, modèle de langue hors de la décision, pari d'ensemble dans un livre à part, sauts d'OMEGA
     étudiés puis règle de stabilité fixée avant les données.
   - [x] **Q7, l'univers** (décision du 05/12, addendum 142, § 5) : les actions et les ETF d'actions (de secteur, et
     thématiques reclassés dans les actions), les ETF de marché et de pays en observation ; les obligations souveraines,
     une étude à part (protocole d'abord), qui n'entre dans OMEGA qu'une fois mesurée.
   - [x] **Protocole du moteur unique** (`Flask/modules/tradebot/protocols/unified_engine.md`) : validé par l'auteur
     le 06/12 (addendum 143). Livre « secteurs » remplacé ; v1 et v2 arrêtés à la réactivation ; modèle de langue :
     explication et intervention bornée quand le sens est évident mais non déclenché (Q4 précisée).
   - [ ] **Avant le 15/12, pour le moteur unique** :
     - [x] étude des sauts d'OMEGA sur l'export du 01/12 (U3, étape 1 ; addendum 144) : 65 % des sauts d'actifs et 21
       des 24 allers-retours de secteur sont des candidats artefacts, d'abord le gallium qui disparaît par moments du
       graphe (clés `flux:risk:*`) ;
     - [x] commande A7 (06/12 au soir ; addendum 144, § 4) : le calcul horaire des risques matériaux est tué par sa
       limite de temps (7 passages sur 15 le 06/12) ; les matériaux non atteints expirent et quittent le graphe ;
     - [x] commande A8 (06/12) : pas de trou du gallium le 06/12 malgré les passages tués (il est atteint avant chaque
       arrêt) ; lenteur d'environ 260 s sur certains calculs de la région Amériques (addendum 144, § 5) ;
     - [x] correction (U3, étape 2), décidée le 06/12 (addendum 144, § 6) : collecte qui s'arrête proprement, clés les
       plus anciennes d'abord, clés datées, lecture par OMEGA jusqu'à 3 heures. #252 déployée le 06/12 à 22:28:49 CET,
       bascule des deux moteurs inscrite au tableau ;
     - [x] contrôle A9 (07/12 ; addendum 144, § 7) : 81 clés datées de moins de 3 h, aucun matériau absent, arrêts
       nommés ; mais des calculs de 5 à 10 minutes (lithium, nickel, arsenic, manganèse), un passage encore tué à 14:45,
       et un débit tombé à 27 clés à 16:00, juste le seuil ;
     - [x] lenteur du calcul horaire (décision du 07/12, addendum 144, § 8) : étapes chronométrées et bornées à 60 s,
       données du matériau collectées une fois pour ses trois régions. #253 déployée le 07/12 à 18:26:37 CET
       (`20261207-182637`) ; premier A9 (§ 9) : plus de blocage ni d'arrêt forcé ; étapes lentes : médias (15 à 43 s),
       gouvernance (15 s). Défaut de ma correction : le signal médias, qui ne dépend pas de la région, était encore
       calculé pour chacune des trois régions ;
     - [x] signal médias une fois par matériau (décision du 07/12 au soir, addendum 144, § 10) : #254 déployée le
       07/12 à 22:49:49 CET (`20261207-224949`), bascule des deux moteurs inscrite au tableau ;
     - [x] A9, nouvelle version, le 12/12 (addendum 145, § 1) : signal médias une fois par matériau, confirmé ; durée
       médiane d'un passage divisée par deux. Restent 16 passages incomplets sur 105, causés par des calculs de 360 à
       1 103 s qui échappent aux bornes : limite souple avalée par un `except Exception` (défaut de ma #252), chemins
       non bornés hors des étapes (défaut de ma #253), attentes de 60 s qui durent jusqu'à 612 s (cause à établir,
       A10) ;
     - [x] A10 le 12/12 (addendum 145, § 7) : défauts 1 et 2 confirmés au journal, cours gardés sans date (quatrième
       défaut), mémoire de la machine saturée ;
     - [x] correction fusionnée le 12/12 (#258, `62ae81b`) ; A11 fait (§ 9) ;
     - [x] déployée le 13/12 à 17:12:14 CET (`0473355`, confirmé par `meta.json`), bascule inscrite au tableau ;
     - [ ] A9 (nouvelle version, période #258 et calculs abandonnés) le 14/12 après un après-midi complet ;
     - [ ] règle de stabilité (U3, étape 3) sur les sauts restants ;
     - essai des fichiers de positions de URA (Global X) et BATT (Amplify) (U1) ;
     - confirmation des réglages d'U5 : seuil 0,10, modèle unique, budget.
   - [ ] **Changements ou niveaux** : encore ouvert.
   - [ ] **Stabilité des appréciations d'OMEGA** (addendum 139, § 7) : la note de la défense a valu 0,95, 0,11, 0,88
     puis 0 en 36 heures. Décision Q6 : étude des sauts sur l'export du 01/12, puis règle fixée dans le protocole.

   Toute décision qui change les entrées des moteurs est datée dans l'audit et touche les deux moteurs de la même façon.

**Plan retenu** :
1. le plan de veille (§ 5) ;
2. une séance de correction des défauts (§ 2.4), prioritaire s'ils empêchent le plein fonctionnement ;
3. le reste, s'il reste du temps.

Le polissage graphique se fait dans une autre conversation.

### 2.4 Défauts relevés, non corrigés

1. **Évaluation de production en retard** (`tradebot_tasks._HorizonCloses`). Le cours y est relu sous un ticker de
   repli, avec des clôtures ajustées des divisions d'actions :
   - maïs : décision sur le contrat à terme (454), évaluation sur l'ETF CORN (17,22) ;
   - ITA : divisé par 3 ;
   - SOXX : à vérifier.

   15 paris BUY/SELL sont passés par ce chemin.
2. **34 des 112 actifs suivis n'ont pas de clôtures archivées** : ils ne sont pas notés, et le v2 n'a pas de rythme pour
   eux.
3. **h* n'est mesuré que pour 1 actif sur 112.** La méthodologie doit le dire à la prochaine réécriture de la section.
4. **Jours fériés non tabulés** dans tout le Trade-Bot, livre « secteurs » compris.
5. **Le tableau de bord n'affiche pas le livre « secteurs ».**
6. **Le déclencheur coûte cher dans le rejeu** : 159 déclenchements en six semaines, des frais presque triplés, et un net
   de +2,32 % contre +2,38 % sans lui. Le protocole n'est pas modifié : la validation jugera.

7. **Sorties v1/v2 au cours de la veille, place ouverte** (addendum 140, § 5, mesuré).
   - Fréquence : 11 sorties sur 49 faites place ouverte, depuis le 14/10. Dix ne sont pas couvertes par l'addendum 120,
     dont AMAT le 04/12 (344,08, la clôture du 03/12, au lieu d'une ouverture à 325,08).
   - Effet : erreurs dans les deux sens, jusqu'à ±550 par position.
   - **Corrigé** : décision de l'auteur du 05/12 ; #250 déployée le 05/12 à 01:21:47 CET, bascule des deux moteurs
     (addendum 140, § 6). A5 du 12/12 : 7 sorties place ouverte depuis, aucune au cours de la veille (addendum 145,
     § 3). L'ouverture archivée d'AMAT le 04/12 est 327,09 : écart estimé −495 au lieu de −554.
8. **Un rendement et le VIX traités comme des actifs négociables** (addendum 142, § 3). `ticker_classifier` classe tout
   symbole en `^` comme `equity_index`.
   - `^TNX` (rendement à 10 ans) comptait parmi les actions de l'étude de classement (effet mesuré, conclusions
     inchangées).
   - Le v1 l'a vendu le 10/11 : perte inscrite de 302 sur la variation du taux lui-même, contre environ 120 sur une
     obligation à 10 ans (estimation).
   - Le v2 a acheté le VIX au comptant, qui ne se négocie pas (−208 inscrits).
   - **Corrigé** (décision de l'auteur du 05/12, addendum 142, § 6) : rendements et indices de volatilité observés,
     jamais négociés ni mesurés parmi les actions ; 7 tests, en échec sur l'ancien code. #251 déployée le 05/12 à
     23:51:22 CET, bascule des deux moteurs inscrite au tableau. A6 du 06/12 : rien à gérer ; à relancer après la séance
     du 07/12.

9. **Z-score de 0,0 fabriqué dans la volatilité des matériaux** (addendum 145, § 2, trouvé en chemin, règle 3) :
   `calculate_zscore_anomaly` rend 0,0 quand la série a moins de 21 prix ou une moyenne nulle, et ce zéro entre dans le
   score de volatilité. Il devrait rester absent.

### 2.5 Retenus de l'audit externe du 05/12 (addendum 141, décision de l'auteur)

1. **Modèles de langue du v1.** En novembre, 78 % des décisions passent par un modèle de langue qui change au gré des
   quotas. À faire : réduire ce rôle et figer un seul modèle. Piste : un protocole qui compare le v1 sans modèle de
   langue (algorithme seul, garde-fou d'OMEGA) au v1 actuel.
2. **global_stress.** Écart-type de 5,4 sur 100 : il ne distingue pas les régimes. À étudier, ou à remplacer.
3. **Critères de retrait de la watchlist.** Un seul retrait en trois mois : les critères sont peut-être trop stricts.

**Fusion des moteurs v1 et v2** : avis du 05/12, pas encore (addendum 141).
- Ni l'un ni l'autre n'a d'avantage mesuré.
- La question « qui fixe le sens » est ouverte.
- Le livre « secteurs » est en validation.
- L'évaluation a encore des défauts.

Proposition : préparer la fusion sur le papier avant le 15/12 (note, décision, protocole), puis la mettre en service à la
réactivation.

### 2.6 Études à venir

- **Obligations souveraines et crises monétaires d'État** (décision Q7 du 05/12) : un épisode de stress souverain (saut
  du taux, de l'écart au Bund ou au Trésor américain, chute de la monnaie) est-il suivi d'une moins bonne tenue de
  l'indice du pays et de ses grandes entreprises contre ACWI ? Protocole sur le modèle du signal précurseur ; sources
  quotidiennes des banques centrales à essayer d'abord. Les seuils de `SOVEREIGN_CEILING` entrent dans la même étude.
- **Le ton de la presse départage-t-il les actions d'un même secteur ?** La recherche RSS et son analyse NLP à l'appel
  des tickers (Investo) existent déjà. Le protocole s'écrit avant tout calcul.
- **Validation prospective du livre « secteurs »**, à la réactivation.

---

## 3. Données de la revue, hors serveur

- **Branche `dev/donnees-revue-tradebot`** (commit `b5c24ef`) : l'export du serveur du 01/12/2026.
  - 13 fichiers, 35,2 Mo, en deux parties.
  - Archive sha256 `40c176330166a5167f576181974052a6e62dbed0d325ca5e208924c4af7758cf` ; le manifeste est dans la branche.
- Cette branche ne contient pas le code. **Elle ne se fusionne jamais.**
- Les études et le rejeu se relancent dessus :
  - `python -m Flask.modules.tradebot.relative_ranking_study <dossier>` (options `--controls`, `--json`) ;
  - `python -m Flask.modules.tradebot.sector_book_replay <dossier>` (option `--sans-declencheur`).

---

## 4. Autres chantiers ouverts

**Détecteur d'événements et histoires de l'Oracle** (addenda 132 et 133) :
- **Faux positifs restants**, à reprendre dans l'audit du détecteur :
  - lettres d'information qui mêlent plusieurs sujets (FirstFT, Daily Memo) ;
  - menaces conditionnelles (« … if key facilities are attacked ») ;
  - déclarations diplomatiques.
- **Histoires en double selon la langue du nom de lieu** :
  - Crimea et Crimée ; Hormuz et Strait of Hormuz ;
  - plus anciennes : Israel/Israël, Russia/Russie, Sudan/Soudan, Iraq/Irak, RDC/RD Congo.
- **Fausses histoires de conflit** : la liste est à l'addendum 133.
- **L'histoire « Congo » (CG) est faite d'événements de la RD Congo.** La lecture est corrigée (addendum 132), pas les
  histoires passées.

**Langues** :
- les noms de pays en allemand ne sont pas lus ;
- les autres langues s'ouvrent dans l'ordre prévu à l'addendum 113 : russe, chinois, allemand, puis arabe. La validation
  porte sur le titre et au moins les 200 premiers caractères du corps (décision de l'auteur).

**Workers et beats : à régler avant l'arrêt du site (15/12), après les tâches déjà programmées** (décision de l'auteur du
07/12/2026, addendum 144, § 8).
- Diagnostic de l'auteur : l'ordonnancement des tâches périodiques et des workers a été réglé sur la limitation des
  appels, qui est budgétaire (quotas d'API gratuits) et non logicielle. Il a été optimisé pour l'état du logiciel à son
  instant ; le logiciel a évolué depuis.
- Symptômes relevés :
  - le calcul horaire des risques des matériaux manque sa limite de temps (relevés A7 et A9) ;
  - des passages démarrent avec plusieurs minutes de retard, signe d'une file `data` chargée ;
  - le verrou anti-doublon était plus court que les passages.
- La #252 et la correction du § 8 en traitent les symptômes, pas la cause.
- Relevé A9 du 12/12 (addendum 145) : après la #254, 16 passages incomplets sur 105. Trois défauts du calcul, à
  corriger dans ce chantier :
  - la limite souple de Celery (`SoftTimeLimitExceeded`, sous-classe d'`Exception`) est avalée par le `except
    Exception` d'`analyze_material_risk` : l'arrêt propre de la #252 ne la voit pas ;
  - des appels non bornés hors des étapes : la volatilité refait l'appel à yfinance quand l'étape « prix » n'a rien
    apporté, pour chaque région ; le délai de 15 s du connecteur yfinance attend l'appel bloqué à sa sortie
    (`shutdown(wait=True)`) ;
  - des attentes bornées à 60 s qui durent jusqu'à 612 s : blocage du processus ou de la machine, à établir par A10.
- 26 et 27 passages les 10 et 11/12 : un redémarrage de l'application en envoie un de plus (« pré-chauffe »).
- Relevés A13 et A14 du 12/12 (addendum 145, § 11) :
  - aucune unité ne déclare `After=postgresql` ;
  - `instance/celerybeat-schedule` pèse 477 Mo, taille anormale pour ce fichier ;
  - la CI teste en Python 3.11, le serveur tourne en 3.12.3 ;
  - 12 processus Celery, le LLM local, les embeddings, PostgreSQL et Grafana tournent sur 24 Go.
- Relevé A10 du 12/12 (addendum 145, § 7) : défauts 1 et 2 confirmés au journal, et corrigés sur la branche (§ 8). La
  mémoire reste : 24 Go, 18,9 Go occupés, 5,8 Go de swap sur 9, mémoire engagée jusqu'à 178 %, échanges avec le swap
  jusqu'à 823 pages/s. Trois arrêts du noyau pour manque de mémoire le 08/12 : deux processus Celery de
  `geopol-slow-worker` (5,7 et 5,8 Go résidents), puis `llama-server`.

**Interface** : sparkline de la carte secteur. Le détail n'est pas consigné dans l'audit : à préciser avec l'auteur.

**Feuille de route** :
- phase 2 du registre ;
- alignement de yfinance : le serveur fait tourner 1.2.0, `requirements.txt` et la CI fixent 0.2.40 ;
- calendrier de marché du Trade-Bot (jours fériés).

**Après l'arrêt : dépôt public et version « light »** (décisions de l'auteur du 15/12/2026). Aucun des deux ne dépend du
serveur ; à commencer après le 21/12.
- **Dépôt public**, pour faire connaître le projet. Ce n'est pas une branche : sur GitHub, la visibilité est celle du
  dépôt entier, et `geopol-analytics` reste privé.
  - Forme : un second dépôt, créé vide par l'auteur, avec un historique neuf. On y copie des fichiers choisis ;
    l'historique du dépôt privé n'y entre jamais.
  - Licence : AGPL-3.0, pour garder un contrôle minimum de la distribution, même gratuite.
    - Le changement de licence plus tard ne vaut que pour les versions suivantes : une version publiée sous AGPL le
      reste pour qui l'a reçue.
    - Des contributions extérieures demanderaient l'accord de leurs auteurs pour changer de licence, sauf accord de
      contribution signé à l'avance.
  - Contenu, travail « chirurgical » : les modules RSS et social, peut-être SDR. Le moteur d'intelligence (OMEGA), les
    chaînes de traitement et les rapports sont exclus.
  - Mesure des dépendances du 15/12 (imports suivis de proche en proche, tests exclus) :
    - RSS : environ 10 fichiers, 3 500 lignes ;
    - social : environ 12 fichiers, 8 300 lignes ;
    - SDR : 25 fichiers, 10 900 lignes, sans lien en tête de module avec le reste du système. Trois imports faits
      dans des fonctions y mènent : `Flask.tasks.sdr_tasks` (deux fois) et `Flask.oracle.oracle_db`. Ils sont à couper.
  - L'export CSV des sources RSS existe déjà (`/api/feeds/export.csv`).
- **Version « light » pour smartphone** : un nouveau programme, simple et portable, tiré de cette année
  d'expérimentation.
  - Il se concentre sur les traitements logiques et mathématiques plutôt que sur l'IA, sauf pour RSS et social.
  - Sans serveur, tout se calcule sur le téléphone. Piste : Python dans une application Android (Chaquopy), à partir
    du code du dépôt public.
  - Non vérifié : la compatibilité de chaque bibliothèque avec Chaquopy. À essayer sur des cas réels avant de choisir.

---

## 5. Plan de veille avant le 21/12

- [x] **Sauvegarde complète hors du serveur** : elle existe depuis le 08/10/2026 (audit de la carte, partie 27).
  - restic chiffré vers Google Drive, chaque nuit vers 03:50 : PostgreSQL entier, 12 bases SQLite, Redis, configuration ;
  - A12 du 12/12 (addendum 145, § 9) : dernier passage réussi le 11/12, 5,6 Gio libres sur Drive.
- [ ] **Phrase secrète de restic et jeton de rclone** gardés hors du serveur par l'auteur (gestionnaire de mots de
  passe). Ils ne sont pas dans la sauvegarde, par construction (partie 27.5) : sans eux, elle est illisible. Ne jamais
  les coller dans une conversation.
- [x] **Dernier export du Trade-Bot** (E1, § 6), décidé par l'auteur le 12/12 (addendum 145, § 10) : la commande du
  01/12, plus le livre « secteurs » et les courbes de valeur des trois livres.
  - Fait le 15/12 à 04:13 CET, en mode `exporter`.
  - Déposé par la même routine que le 01/12 sur la branche de données `dev/donnees-revue-tradebot` (`df51876`,
    dossier `export_20261215/`).
- [x] **Dernier soir** (V1, § 6) : dernier passage de sauvegarde, `verify`, test de restauration dans une base jetable.
  Réussi du 14/12 à 23:14 au 15/12 à 02:16 (addendum 145, § 15).
  - Sauvegarde : quatre instantanés, dont `config` `71fca658` avec `SOURCES` et `bulk_data`.
  - Vérification : OK.
  - Restauration : `series_archive` 2 986 021 lignes, `tradebot_audit_log` 5 749.
  - Non éprouvé : la restauration de SQLite, de Redis et de la config ; une autre machine ; la place restante sur
    Drive.
- [ ] **Pause datée dans l'audit** : heure d'arrêt, dernier état des trois livres (A1, et l'état du v1 et du v2).
- [x] **Données et configuration absentes de la sauvegarde** (A14).
  - X1 : 22 chemins ajoutés le 12/12 (environ 1,4 Go), présents dans l'instantané `config` du 13/12 (`fddcb278`,
    1 880 fichiers des dossiers ajoutés) ; Drive à 5 Go libres.
  - X2 : `SOURCES` (636 Mo) et `Flask/security_governance/bulk_data` (807 Mo) ajoutés le 14/12, présents dans
    l'instantané `config` `71fca658` du 14/12.
  - Le fond de carte (137,6 Go), les modèles et les index RAG se retéléchargent ou se recalculent.
- [x] **Procédure de redémarrage écrite** : `Flask/modules/backup/PROCEDURE_REDEMARRAGE.md` (12/12). L'étape PostgreSQL
  est éprouvée par V1 (15/12) ; le reste n'a jamais été joué de bout en bout.

---

## 6. Commandes serveur

Les commandes préparées pendant les sessions sont rangées dans le dossier temporaire de la session. Ce dossier peut
disparaître ; les addenda décrivent leur rôle et leurs résultats. Les cinq qui servent dans les jours qui viennent sont
recopiées ici.

Toutes sont en lecture seule, sauf A4, qui n'écrit qu'avec `APPLIQUER=1`.
1. Coller le bloc dans un fichier.
2. Le lancer avec `bash fichier.sh` : un collage direct dans le terminal a déjà perdu la ligne de tête du heredoc.

### A1 — Contrôle du livre « secteurs » (addendum 136)

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule : contrôle du livre « secteurs » après son déploiement (addendum 136). Rien n'est écrit.
import json, os
from datetime import datetime, timezone
import psycopg2, psycopg2.extras
from Flask.utils.redis_cache import redis_conn
from Flask.tasks.tradebot_tasks import _get_price_quote

pg = psycopg2.connect(os.environ['DATABASE_URL']); pg.set_session(readonly=True)
cur = pg.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("SELECT to_regclass('tradebot_sector_book') AS t")
if not cur.fetchone()['t']:
    print('Table tradebot_sector_book absente : le redémarrage de l’application ne l’a pas encore créée')
else:
    cur.execute("SELECT state, updated_at FROM tradebot_sector_book WHERE id = 1")
    row = cur.fetchone()
    if not row:
        print('Aucun état enregistré : la tâche geopol.tradebot.sector_step n’a pas encore tourné')
    else:
        st = row['state']
        print(f"État du {row['updated_at']} : valeur {st['equity']:.2f} (capital {st['capital']:.2f}, plus haut "
              f"{st['peak']:.2f}) ; brut {st['gross']:+.2f}, frais {st['fees']:.2f}, emprunt {st['borrow']:.2f}")
        print(f"Dernière rotation : {st.get('last_rotation')} ; disjoncteur : {st.get('breaker_until') or 'non'}")
        book = st.get('book') or {}
        print('Notes de référence des secteurs :', {k: v for k, v in (book.get('ref') or {}).items()},
              '; échelle', book.get('scale'))
        pos = sorted(st['positions'].items(), key=lambda kv: kv[1]['value'])
        print(f"Positions : {len(pos)} ; ordres en attente : {len(st['pending'])}")
        for a, p in pos[:5] + pos[-5:]:
            print(f"   {a:10s} {p['value']:+12.2f} au cours {p['price']}")
cur.execute("""SELECT event_type, count(*) AS n, max(created_at) AS last FROM tradebot_audit_log
               WHERE event_type LIKE 'shadow_sector_%%' GROUP BY event_type ORDER BY event_type""")
print('Journal :', [(r['event_type'], r['n'], str(r['last'])[:19]) for r in cur.fetchall()])
cur.execute("""SELECT event_type, ticker, detail, created_at FROM tradebot_audit_log
               WHERE event_type IN ('shadow_sector_rotation', 'shadow_sector_trigger') ORDER BY id DESC LIMIT 3""")
for r in cur.fetchall():
    d = r['detail'] if isinstance(r['detail'], dict) else json.loads(r['detail'])
    print(f"  {str(r['created_at'])[:19]} {r['event_type']} {d.get('cause', '')} secteurs {d.get('sectors')} "
          f"notes {d.get('notes')} poids {d.get('weights')} paniers {d.get('baskets', 'non publiés (avant le 03/12)')}")
cur.execute("""SELECT detail FROM tradebot_audit_log WHERE event_type = 'shadow_sector_unpriced' ORDER BY id DESC
               LIMIT 5""")
unpriced = cur.fetchall()
if unpriced:
    print('Sans séance connue (à examiner) :', [r['detail'] for r in unpriced])
pg.close()
rc = redis_conn()
hist = rc.lrange('tradebot:portfolio:sectors:equity_history', 0, 2)
print('Courbe de valeur (3 derniers points) :', [json.loads(h)['total_value'] for h in hist] if hist else 'vide')
q = _get_price_quote('ACWI', rc, datetime.now(timezone.utc))
print('ACWI au cache des cours :', q if q else 'absent (marquage à la clôture archivée, exécution à l’ouverture)')
PY
```

### A2 — Jour en cours des parts de presse, signaux faibles (addendum 130)

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (30/11/2026, addendum 130). Un événement du module des signaux faibles est écrit pendant la journée qu'il
# lit, donc sur une journée incomplète.
# 1. État publié : jour en cours écarté ou non (clé today_incomplete), dernières lectures des parts.
# 2. Pour chaque événement des 60 derniers jours d'un jour TERMINÉ, le niveau relu aujourd'hui sur la série complète (même
#    calcul que le module : detect.detect, paramètres de la mesure). « Non confirmé » : niveau que la journée complète ne
#    donne plus.
import json, collections, redis
from datetime import date, timedelta, datetime, timezone
from Flask.modules.weak_signals import detect, registry
from Flask.modules.weak_signals.store import PgSignalStore
r = redis.Redis(host='localhost', port=6379, socket_timeout=3, decode_responses=True)
st = json.loads(r.get('weak_signals:status') or '{}')
print('État publié le', st.get('generated_at'))
for name in ('media_sectors', 'media_themes'):
    rec = (st.get('recorders') or {}).get(name) or {}
    print(f"  {name} : jour en cours écarté = {rec.get('today_incomplete', 'clé absente (règle non déployée)')} ; "
          f"observations {rec.get('observations')} ; erreur {rec.get('error')}")
for x in st.get('series') or []:
    if x.get('metric') == 'med.sector_share':
        print(f"  {x.get('subject'):16} dernier jour {x.get('last_day')} | part {x.get('raw')} | z {x.get('z')} | {x.get('level')}")
store = PgSignalStore()
today = datetime.now(timezone.utc).date()
RANK = {'none': 0, 'watch': 1, 'active': 2, 'extreme': 3}
per_metric = collections.defaultdict(collections.Counter)
details = []
cache = {}
for e in store.events(since=today - timedelta(days=60)):
    day = e['day'] if isinstance(e['day'], date) else date.fromisoformat(str(e['day'])[:10])
    if day >= today:
        continue                                            # journée en cours : pas encore jugeable
    metric = registry.BY_ID.get(e['metric'])
    if metric is None:
        continue
    key = (e['metric'], e['subject'])
    if key not in cache:
        cache[key] = store.series(e['metric'], e['subject'], since=today - timedelta(days=200))
    reading, cls = detect.detect(cache[key], day, **metric.detect_kwargs())
    now_level = cls.level if reading.status == detect.OK else 'none'
    confirmed = RANK.get(now_level, 0) >= RANK.get(e['level'], 0)
    c = per_metric[e['metric']]
    c['événements'] += 1
    c['confirmés' if confirmed else 'non confirmés'] += 1
    if not confirmed and e['level'] in ('active', 'extreme'):
        c['non confirmés actifs ou extrêmes (comptés par OMEGA)'] += 1
    if not confirmed:
        final = cache[key].get(day)
        details.append(f"  {e['metric']:20} {e['subject']:28} {day} | écrit {e['level']:7} z {e['z'] and round(e['z'], 2)} "
                       f"valeur {e['raw']} | relu {now_level:7} z {reading.z and round(reading.z, 2)} valeur {final}")
print(f"\nÉvénements des 60 derniers jours (jours terminés), relus sur la série complète :")
for m, c in sorted(per_metric.items()):
    print(f"  {m:28} {dict(c)}")
print(f"\nNon confirmés : {len(details)} ; 80 premiers :")
print('\n'.join(details[:80]))
PY
```

### A3 — Premier jour du livre « secteurs » : erreur de marquage et plus haut (addendum 137)

**Faite le 03/12 à 20:00 CET** (addendum 139) : contrôle unique, à ne pas relancer ; gardée comme modèle. Elle devait se
lancer le 03/12 à partir de 02:30 CET. L'archive de la nuit commence à 00:50 UTC (01:50 CET) et dure plusieurs
minutes ; elle donne alors la clôture du 02/12 de chaque actif.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (02/12/2026, addendum 137) : le premier jour du livre « secteurs ». Rien n'est écrit.
# 1. Chaque exécution : heure, séance, cours, montant ; la clôture archivée de la séance précédente ; et ce qu'un
#    marquage à cette clôture, antérieure à l'exécution, a pu fausser (borne de l'erreur, par position et au total).
# 2. Les positions : séance du cours que le cache sert maintenant, comparée à la séance de l'exécution.
# 3. La courbe de valeur, point par point, avec le plus haut.
import json, os
from datetime import datetime, timezone
import psycopg2, psycopg2.extras
from Flask.utils.redis_cache import redis_conn
from Flask.modules.archive.store import PgArchiveStore
from Flask.modules.tradebot.config import get_tracked_assets
from Flask.modules.tradebot.inertia import closes_from_rows
from Flask.tasks.tradebot_tasks import _get_price_quote

pg = psycopg2.connect(os.environ['DATABASE_URL']); pg.set_session(readonly=True)
cur = pg.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("""SELECT event_type, ticker, detail, created_at FROM tradebot_audit_log
               WHERE event_type IN ('shadow_sector_fill', 'shadow_sector_trade') ORDER BY id""")
done = cur.fetchall()
cur.execute("SELECT state FROM tradebot_sector_book WHERE id = 1")
row = cur.fetchone()
pg.close()
st = row['state'] if row else {'positions': {}, 'peak': None}
tracked, store, rc, now = get_tracked_assets(), PgArchiveStore(), redis_conn(), datetime.now(timezone.utc)

def symbol(asset):
    return 'ACWI' if asset == 'ACWI' else ((tracked.get(asset) or {}).get('tickers') or [asset])[0]

print('1. Exécutions')
total, sessions = 0.0, {}
for r in done:
    d = r['detail'] if isinstance(r['detail'], dict) else json.loads(r['detail'])
    asset, price, delta = r['ticker'], d.get('price'), d.get('delta')
    session = d.get('session') or str(r['created_at'])[:10]
    sessions[asset] = session
    closes = closes_from_rows(store.rows('prices:yfinance', symbol(asset),
                                         since=datetime(2026, 11, 20, tzinfo=timezone.utc)))
    before = [(day, c) for day, c in closes if day.isoformat() < session]
    after = [(day, c) for day, c in closes if day.isoformat() == session]
    prev_day, prev = before[-1] if before else (None, None)
    wrong = delta * (prev / price - 1.0) if (prev and price and delta is not None) else None
    total += wrong or 0.0
    print(f"  {str(r['created_at'])[:19]} {r['event_type'][7:]:12} {asset:10} {symbol(asset):10} séance {session} "
          f"cours {price} montant {delta} | clôture précédente {prev_day} {prev} | "
          f"erreur possible {None if wrong is None else round(wrong, 2)} | clôture de la séance {after[-1][1] if after else 'pas encore archivée'}")
print(f"  Erreur possible au total, si toutes les positions avaient été marquées à la clôture précédente : {total:+.2f}")

print('2. Positions : séance du cours servi maintenant, contre séance de l’exécution')
for asset, pos in sorted(st['positions'].items()):
    if asset == 'ACWI':                       # hors du cache des cours : sa dernière clôture archivée
        closes = closes_from_rows(store.rows('prices:yfinance', 'ACWI', since=datetime(2026, 11, 20, tzinfo=timezone.utc)))
        q = {'price': closes[-1][1], 'as_of': closes[-1][0].isoformat(), 'stale': False} if closes else None
    else:
        q = _get_price_quote(asset, rc, now)
    seen = (q or {}).get('as_of')
    flag = 'ANTÉRIEUR' if seen and sessions.get(asset) and str(seen)[:10] < sessions[asset] else ''
    print(f"  {asset:10} position au cours {pos['price']} | cache : {None if not q else q.get('price')} séance {seen} "
          f"{'périmé' if (q or {}).get('stale') else ''} | exécution {sessions.get(asset)} {flag}")

print('3. Courbe de valeur (du plus ancien au plus récent)')
points = [json.loads(h) for h in reversed(rc.lrange('tradebot:portfolio:sectors:equity_history', 0, -1))]
top = max(points, key=lambda p: p['total_value']) if points else None
for p in points:
    print(f"  {p['timestamp'][:19]} valeur {p['total_value']:.2f} positions {p['positions_count']} en attente "
          f"{p['pending']} brut {p['gross']:+.2f} frais {p['fees']:.2f}{'  <- plus haut de la courbe' if p is top else ''}")
print('Plus haut enregistré dans l’état :', st.get('peak'))
PY
```

### A4 — Remise du plus haut du livre « secteurs » (décision de l'auteur, addendum 138)

**Sans objet depuis le 04/12** (plus haut dépassé, addendum 139) ; gardée comme modèle d'écriture sous verrou.
Seulement si A3 montre que le plus haut du 02/12 vient du marquage à un cours antérieur à l'exécution. D'abord
`bash fichier.sh` (aperçu, rien n'est écrit), puis `APPLIQUER=1 bash fichier.sh`.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && APPLIQUER="${APPLIQUER:-0}" .venv/bin/python3 - <<'PY'
# Remise du plus haut du livre « secteurs » à la valeur du moment (décision de l'auteur, nuit du 02 au 03/12/2026,
# addendum 137). À lancer seulement si la commande A3 a montré que le plus haut du 02/12 vient du marquage à un cours
# antérieur à l'exécution.
# Sans APPLIQUER=1 : aperçu, rien n'est écrit.
# Avec APPLIQUER=1 : sous le verrou du livre (aucun pas ne tourne pendant l'écriture), l'ancien plus haut est consigné au
# journal (shadow_sector_peak_reset), puis le plus haut prend la valeur du moment. Rien d'autre ne change.
import json, os, sys
import psycopg2, psycopg2.extras
from Flask.utils.redis_cache import redis_conn

APPLY = os.environ.get('APPLIQUER') == '1'
LOCK = 'tradebot:sectors:lock'
rc = redis_conn()
if APPLY and not rc.set(LOCK, 'remise du plus haut (commande 137)', nx=True, ex=120):
    sys.exit('Un pas du livre est en cours : relancer dans une minute.')
pg = psycopg2.connect(os.environ['DATABASE_URL'])
try:
    cur = pg.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT state FROM tradebot_sector_book WHERE id = 1 FOR UPDATE")
    row = cur.fetchone()
    if not row:
        sys.exit('Aucun état enregistré : rien à remettre.')
    st = row['state'] if isinstance(row['state'], dict) else json.loads(row['state'])
    equity, peak = st['equity'], st['peak']
    print(f"Valeur {equity:.2f} ; plus haut {peak:.2f} ; recul {(peak - equity) / peak:.4%} ; "
          f"disjoncteur : {st.get('breaker_until') or 'non'}")
    if st.get('breaker_until'):
        sys.exit('Disjoncteur actif : rien à faire, sa reprise remet déjà le plus haut à la valeur du moment.')
    if peak <= equity:
        sys.exit('Le plus haut est déjà la valeur du moment : rien à faire.')
    if not APPLY:
        print(f"Aperçu : le plus haut passerait de {peak:.2f} à {equity:.2f}. Rien n'est écrit ; relancer avec APPLIQUER=1.")
    else:
        st['peak'] = equity
        cur.execute("UPDATE tradebot_sector_book SET state = %s, updated_at = NOW() WHERE id = 1",
                    (json.dumps(st, default=str),))
        cur.execute("INSERT INTO tradebot_audit_log (event_type, ticker, action, detail) VALUES (%s, %s, %s, %s)",
                    ('shadow_sector_peak_reset', None, None,
                     json.dumps({'book': 'sectors', 'old_peak': peak, 'new_peak': equity,
                                 'why': "addendum 137 : plus haut issu d'un marquage à un cours antérieur à l'exécution"})))
        pg.commit()
        print(f"Écrit : plus haut {peak:.2f} → {equity:.2f} ; ancien plus haut consigné (shadow_sector_peak_reset).")
finally:
    pg.rollback()
    pg.close()
    if APPLY:
        rc.delete(LOCK)
PY
```

### A5 — Sorties v1/v2 au cours de la veille, place ouverte (addendum 140), avant et après la #250

À lancer après l'archivage de la nuit (à partir de 02:30 CET), pour que la séance de la dernière sortie soit archivée.
Version du 12/12 : les sorties d'avant et d'après le déploiement de la #250 (05/12, 01:21:47 CET) sont comptées à part ;
la dernière ligne donne le compte attendu à zéro. Logique essayée sur une fausse base et une fausse archive (doublures :
elles prouvent le découpage, pas les données).

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (04/12/2026, addendum 140 ; relance après la #250) : les sorties des livres v1 et v2 faites, place
# ouverte, au cours de clôture de la séance précédente. position_price accepte un cours « frais » (au plus une séance
# manquante) qui ne précède pas l'ouverture de la position (addendum 120) ; après l'ouverture de la place, la clôture de
# la veille l'est encore. La #250 (déployée le 05/12/2026 à 01:21:47 CET) n'accepte plus, place ouverte, que le cours du
# jour. Pour chaque sortie depuis le 14/10 : place ouverte à l'heure de la sortie ? cours de sortie égal (à 0,05 % près)
# à la clôture précédente ? hors de l'intervalle bas-haut de la séance ? Les sorties postérieures à la #250 sont comptées
# à part : attendu, aucune au cours de la veille place ouverte (sauf jour férié). Rien n'est écrit.
# Seules les places boursières sont examinées (market_hours.EXCHANGES) : cryptomonnaies, contrats à terme et change,
# cotés en continu ou presque, n'ont pas de « clôture de la veille » au même sens ; ils sont comptés à part.
import json, os, collections
from datetime import datetime, timedelta, timezone
import psycopg2, psycopg2.extras
from Flask.modules.archive.store import PgArchiveStore
from Flask.modules.tradebot import market_hours
from Flask.modules.tradebot.config import get_tracked_assets, resolve_asset_id

DEPLOY_250 = datetime(2026, 12, 5, 0, 21, 47, tzinfo=timezone.utc)      # 05/12/2026 01:21:47 CET
pg = psycopg2.connect(os.environ['DATABASE_URL']); pg.set_session(readonly=True)
cur = pg.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("""SELECT event_type, ticker, action, detail, created_at FROM tradebot_audit_log
               WHERE event_type IN ('position_closed', 'shadow_position_closed') AND created_at >= '2026-10-14'
               ORDER BY created_at""")
closes = cur.fetchall()
pg.close()
tracked, store = get_tracked_assets(), PgArchiveStore()
counts = collections.Counter()
flagged = []
for r in closes:
    d = r['detail'] if isinstance(r['detail'], dict) else json.loads(r['detail'])
    book = d.get('book', 'main')
    price, t = d.get('price'), r['created_at'].astimezone(timezone.utc)
    when = 'après #250' if t >= DEPLOY_250 else 'avant #250'
    counts[(book, when, 'sorties')] += 1
    cfg = tracked.get(resolve_asset_id(r['ticker'])) or {}
    symbol = (cfg.get('tickers') or [r['ticker']])[0]
    market = market_hours.market_of(symbol, cfg.get('class'))
    if not market or not price:
        counts[(book, when, 'place ou cours inconnus')] += 1
        continue
    if market not in market_hours.EXCHANGES:
        counts[(book, when, f'marché continu ({market}) : non examiné')] += 1
        continue
    if not market_hours.is_open(market, t):
        counts[(book, when, 'place fermée')] += 1
        continue
    counts[(book, when, 'place ouverte')] += 1
    session = market_hours.last_session_date(market, t)
    try:
        rows = store.rows('prices:yfinance', symbol, since=t - timedelta(days=12), until=t + timedelta(days=2))
    except Exception as e:
        counts[(book, when, 'archive illisible')] += 1
        print('  archive illisible :', r['ticker'], e)
        continue
    bars = {(row['ts'].date() if hasattr(row['ts'], 'date') else row['ts']): row['value'] for row in rows
            if isinstance(row.get('value'), dict)}
    before = sorted(day for day in bars if day < session and bars[day].get('close'))
    prev = bars[before[-1]]['close'] if before else None
    bar = bars.get(session) or {}
    low, high, opening = bar.get('low'), bar.get('high'), bar.get('open')
    same_as_prev = prev is not None and abs(price / prev - 1) < 0.0005
    outside = low is not None and high is not None and not (low <= price <= high)
    if same_as_prev:
        counts[(book, when, 'au cours de la veille')] += 1
    if outside:
        counts[(book, when, 'hors de la séance')] += 1
    if not bar:
        counts[(book, when, 'séance absente de l’archive')] += 1
    if same_as_prev or outside:
        flagged.append((str(r['created_at'])[:19], when, book, r['ticker'], r['action'], d.get('reason'), price, prev,
                        opening, low, high, session, same_as_prev, outside))
print('Sorties depuis le 14/10, par livre, avant et après la #250 (05/12, 01:21:47 CET) :')
for book, when in sorted({(b, w) for b, w, _ in counts}):
    print(f"  {book:5} {when}", {k: v for (b, w, k), v in sorted(counts.items()) if (b, w) == (book, when)})
print(f"\nSorties place ouverte au cours de la veille ou hors de la séance : {len(flagged)}")
print("  heure (serveur)     période     livre actif  sens raison  sortie  veille  ouverture  bas  haut  séance  =veille  hors")
for f in flagged:
    print('  ', *f)
late = [f for f in flagged if f[1] == 'après #250' and f[12]]
print(f"\nAprès la #250, place ouverte, au cours de la veille : {len(late)} (attendu : 0, sauf jour férié)")
PY
```

### A6 — Rendements et VIX, observés, jamais négociés (addendum 142)

Lecture seule. À lancer après le déploiement, avec `DEPUIS` à l'heure du déploiement (par exemple
`DEPUIS='2026-12-06 10:00+01'`). Attendu : aucune ouverture, aucune décision hors analyse manuelle du super-administrateur ;
une position déjà ouverte se gère jusqu'à sa sortie.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && DEPUIS="${DEPUIS:-2026-12-05}" .venv/bin/python3 - <<'PY'
# Lecture seule (addendum 142) : rendements et indices de volatilité, observés, jamais négociés. Rien n'est écrit.
# 1. Actifs suivis que la règle reconnaît ; 2. positions ouvertes et ordres en attente sur eux (ils se gèrent jusqu'à leur
# sortie, aucun n'en ouvre de nouveau) ; 3. depuis DEPUIS (date ou heure du déploiement) : décisions, ouvertures et refus.
import os
import psycopg2, psycopg2.extras
from Flask.modules.tradebot.config import get_tracked_assets, observed_only_family, tradable
since = os.environ['DEPUIS']
tracked = get_tracked_assets()
observed = {a: observed_only_family(a, c) for a, c in tracked.items() if not tradable(a, c)}
print('Actifs suivis observés seulement :', observed or 'aucun')
ids = sorted(set(observed) | {'^TNX', '^VIX', '^IRX', '^FVX', '^TYX', '^VIX3M'})
pg = psycopg2.connect(os.environ['DATABASE_URL']); pg.set_session(readonly=True)
cur = pg.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("SELECT * FROM tradebot_trades WHERE is_open = TRUE AND asset_id = ANY(%s)", (ids,))
rows = cur.fetchall()
print(f'\nPositions ouvertes : {len(rows)}')
for r in rows:
    print('  ', {k: r.get(k) for k in ('book', 'asset_id', 'action', 'entry_price', 'quantity', 'opened_at', 'created_at') if k in r})
cur.execute("SELECT book, asset_id, action, status, target_session, decided_at FROM tradebot_pending_orders "
            "WHERE status = 'pending' AND asset_id = ANY(%s)", (ids,))
rows = cur.fetchall()
print(f'Ordres en attente : {len(rows)}', *[dict(r) for r in rows], sep='\n   ')
cur.execute("SELECT asset_id, action, COUNT(*) AS n, MIN(created_at) AS premier, MAX(created_at) AS dernier "
            "FROM tradebot_recommendations WHERE asset_id = ANY(%s) AND created_at >= %s GROUP BY 1, 2 ORDER BY 1, 2",
            (ids, since))
rows = cur.fetchall()
print(f'\nDécisions depuis {since} (attendu : aucune, sauf une analyse manuelle du super-administrateur) : {len(rows)}')
for r in rows:
    print('  ', dict(r))
cur.execute("SELECT event_type, ticker, action, detail, created_at FROM tradebot_audit_log WHERE ticker = ANY(%s) "
            "AND created_at >= %s AND event_type IN ('position_opened', 'shadow_position_opened', 'order_blocked', "
            "'shadow_order_blocked') ORDER BY created_at", (ids, since))
rows = cur.fetchall()
print(f'Ouvertures et refus depuis {since} (attendu : aucune ouverture) : {len(rows)}')
for r in rows:
    print('  ', str(r['created_at'])[:19], r['event_type'], r['ticker'], r['action'], str(r['detail'])[:120])
pg.close()
PY
```

### A7 — Nœuds des matériaux d'OMEGA : pourquoi le gallium disparaît (addendum 144)

Lecture seule. Elle montre les scores, les durées de vie restantes et la date de calcul des clés du gallium, du cuivre,
du tungstène et du titane, les clés sans score, les scores proches du seuil de 50, et les nœuds de matériaux présents
dans le graphe. Elle extrait aussi le journal du calcul horaire depuis le 15/11, si le journal remonte jusque-là.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (addendum 144) : nœuds des matériaux d'OMEGA (clés flux:risk:*), cause des disparitions du gallium.
# Rien n'est écrit. Les clés sont recalculées chaque heure (minute 0, precompute_flux_risk), durée de vie 2 h ;
# OMEGA ne lit que celles dont le score atteint 50, et saute sans le dire un score absent.
import json
from Flask.utils.redis_cache import redis_conn
r = redis_conn()
keys = sorted(k.decode() if isinstance(k, bytes) else k for k in r.keys('flux:risk:*'))
print('Clés flux:risk:* :', len(keys))
for mat in ('GALLIUM', 'COPPER', 'TUNGSTEN', 'TITANIUM'):
    for region in ('EU27', 'AMERICAS', 'ASIAPAC'):
        k = f'flux:risk:{mat}:{region}'
        raw = r.get(k)
        d = json.loads(raw) if raw else {}
        print(f"  {k:30} durée restante {r.ttl(k):6} s  score {d.get('risk_score')}  calculé {d.get('updated_at')}  "
              f"source {d.get('data_source')}")
sans_score = [k for k in keys if (json.loads(r.get(k) or 'null') or {}).get('risk_score') is None]
print('Clés sans score :', len(sans_score), sans_score[:20])
proches = [(k, (json.loads(r.get(k) or 'null') or {}).get('risk_score')) for k in keys]
print('Scores entre 40 et 60 :', [(k, s) for k, s in proches if isinstance(s, (int, float)) and 40 <= s <= 60])
g = json.loads(r.get('omega:network_graph') or '{}')
print('Nœuds de matériaux du graphe :', sorted(n['id'] for n in g.get('nodes', []) if str(n.get('id', '')).startswith('flux_')))
PY
echo '--- Journal du calcul horaire (depuis le 15/11, 60 dernières lignes) ---'
journalctl --since "2026-11-15" --no-pager 2>/dev/null | grep -E "Flux risk pré-calculé|Erreur calcul risque (GALLIUM|COPPER|TUNGSTEN|TITANIUM)|precompute_flux_risk" | tail -60
```

### A8 — Trous des chemins par matériau, rapprochés des passages tués (addendum 144, § 4)

Lecture seule. Elle liste, scan par scan depuis `DEPUIS` (le 06/12 par défaut), le nombre de chemins publiés par OMEGA
qui passent par le gallium, le cuivre, le tungstène et le titane, à chaque changement. Ces heures se comparent à celles
des passages tués du journal de A7 (10:00 à 14:20, 16:00 à 16:20, 18:00 à 18:20). Elle donne aussi l'ordre d'écriture
des 81 clés au dernier passage et les écarts de plus de 60 s, pour repérer les matériaux lents.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && DEPUIS="${DEPUIS:-2026-12-06}" .venv/bin/python3 - <<'PY'
# Lecture seule (addendum 144) : présence des chemins par matériau dans les publications d'OMEGA archivées, scan par
# scan, à rapprocher des passages du calcul horaire tués par la limite de temps (journal de A7). Rien n'est écrit.
import os, json
from datetime import datetime
import psycopg2
from Flask.utils.redis_cache import redis_conn
since = os.environ['DEPUIS']
pg = psycopg2.connect(os.environ['DATABASE_URL']); pg.set_session(readonly=True)
cur = pg.cursor()
cur.execute("SELECT observed_at, readings->'omega_directions'->>'computed_at', readings->'omega_directions'->'explanations' "
            "FROM tradebot_v2_observations WHERE observed_at >= %s ORDER BY observed_at", (since,))
MATS = ('GALLIUM', 'COPPER', 'TUNGSTEN', 'TITANIUM')
prev = None
print(f'Chemins par matériau dans les publications archivées depuis {since} (heure du serveur), à chaque changement :')
for at, computed, expl in cur.fetchall():
    if not isinstance(expl, dict):
        continue
    texts = [str(p[1]) for e in expl.values() if isinstance(e, dict) for p in (e.get('paths') or [])
             if isinstance(p, list) and len(p) > 1]
    now = tuple(sum(1 for t in texts if m in t) for m in MATS)
    if now != prev:
        print('  ', at.astimezone().strftime('%d/%m %H:%M'), dict(zip(MATS, now)), ' publication', computed)
        prev = now
pg.close()
r = redis_conn()
rows = []
for k in r.keys('flux:risk:*'):
    k = k.decode() if isinstance(k, bytes) else k
    d = json.loads(r.get(k) or 'null') or {}
    rows.append((str(d.get('updated_at')), k))
rows.sort()
print("\nÉcriture des 81 clés au dernier passage : écarts de plus de 60 s entre deux clés")
last = None
for ts, k in rows:
    try:
        t = datetime.fromisoformat(ts)
    except ValueError:
        continue
    if last and (t - last).total_seconds() > 60:
        print(f'   {(t - last).total_seconds():6.0f} s avant {k} ({ts})')
    last = t
print('Clé la plus ancienne :', rows[0] if rows else None, ' ; la plus récente :', rows[-1] if rows else None)
PY
```

### A9 — Calcul horaire des risques des matériaux : bilan des passages depuis la #253 (addendum 145, §§ 1, 12 et 13)

Lecture seule. Version du 14/12 : chaque passage depuis le déploiement de la #253 (07/12, 18:26:37 CET), par jour et par
période (#253, #254, #258 depuis le 13/12 à 17:12:14 CET) ; fin (complet, arrêté au budget ou à la limite souple, tué à
la limite dure), durée, clés non rafraîchies, calculs abandonnés à 180 s ; durée des étapes des calculs de plus de 30 s ;
signal médias recalculé pour une deuxième région d'un matériau dans un même passage. Attendu sous la #258 : aucun
passage tué, aucun calcul de plus de 180 s, des calculs abandonnés nommés. Lecture du journal essayée sur les lignes
réelles du 07/12 et sur des lignes au format de la #258 (doublures).

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (addendum 145, § 13) : contrôle des #253, #254 et #258 sur plusieurs jours. Rien n'est écrit.
# 1. Clés flux:risk:* : âge, étapes coupées au dernier calcul ; lecture publiée par OMEGA (meta.flux_risk).
# 2. Journal du calcul horaire depuis le déploiement de la #253 (07/12/2026, 18:26:37 CET), passage par passage :
#    complet, arrêté (budget ou limite souple), tué (limite dure) ; durée ; clés non rafraîchies ; calculs abandonnés à
#    180 s (#258, déployée le 13/12/2026 à 17:12:14 CET). Résumé par jour et par période (#253, #254, #258).
# 3. Calculs de plus de 30 s (lignes « calcul lent ») : durée des étapes, étapes coupées ; signal médias recalculé pour
#    une deuxième région d'un même matériau dans un même passage (attendu après la #254 : jamais ; une région qui
#    réutilise le signal n'a pas d'étape « medias »). Seuls les calculs de plus de 30 s sont au journal : contrôle partiel.
import ast, collections, json, re, statistics, subprocess
from datetime import datetime, timezone

DEPLOY_253, DEPLOY_254, DEPLOY_258 = '2026-12-07 18:26:37', '2026-12-07 22:49:49', '2026-12-13 17:12:14'   # CET

print('1. Clés et lecture d’OMEGA')
try:
    from Flask.utils.redis_cache import redis_conn
    r = redis_conn()
    now = datetime.now(timezone.utc)
    ages, sans_date = [], []
    for k in sorted((k.decode() if isinstance(k, bytes) else k) for k in r.keys('flux:risk:*')):
        d = json.loads(r.get(k) or 'null') or {}
        try:
            ages.append(((now - datetime.fromisoformat(d['stored_at'])).total_seconds() / 3600, k, d.get('timeouts') or []))
        except (KeyError, TypeError, ValueError):
            sans_date.append(k)
    ages.sort()
    print(f'  Clés datées : {len(ages)} ; sans date : {len(sans_date)}', sans_date[:10])
    if ages:
        print(f'  Âge : de {ages[0][0]:.2f} h ({ages[0][1]}) à {ages[-1][0]:.2f} h ({ages[-1][1]})')
    cut_now = [(k, t) for _, k, t in ages if t]
    print(f'  Clés dont une étape a été coupée au dernier calcul : {len(cut_now)}', cut_now[:10])
    g = json.loads(r.get('omega:network_graph') or '{}')
    print('  Lecture publiée par OMEGA (meta.flux_risk) :',
          json.dumps((g.get('meta') or {}).get('flux_risk'), ensure_ascii=False))
    print('  Nœuds de matériaux dans le graphe :',
          sum(1 for n in g.get('nodes', []) if str(n.get('id', '')).startswith('flux_')))
except Exception as e:                                   # la suite se lit quand même
    print('  Redis illisible :', e)

print('\n2. Journal du calcul horaire depuis le déploiement de la #253')
cmd = (f"journalctl --since '{DEPLOY_253}' --no-pager 2>/dev/null | "
       "grep -E 'precompute_flux_risk|calcul lent|calcul abandonné|Flux risk pré-calculé'")
lines = subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.splitlines()
LINE = re.compile(r'celery\[(\d+)\]: \[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+: \w+/([\w-]+)\] (.*)$')
SLOW = re.compile(r'flux:risk:(\w+):(\w+) : calcul lent, (\d+) s(?: ; étapes (\{.*?\}) ; coupées (\[.*?\]))?')
DONE = re.compile(r'precompute_flux_risk\[([\w-]+)\] succeeded in ([\d.]+)s: (\{.*\})\s*$')
KILL = re.compile(r'Hard time limit \((\d+)s\) exceeded for \S*precompute_flux_risk\[([\w-]+)\]')
FAIL = re.compile(r'precompute_flux_risk\[([\w-]+)\] raised unexpected: (.*)$')
STOP = re.compile(r'precompute_flux_risk arrêté \((\w+)\) : (\d+)/\d+ clés non rafraîchies')
ABANDON = re.compile(r'flux:risk:(\w+):(\w+) : calcul abandonné après (\d+) s')


def period(at):
    return '#253' if at < DEPLOY_254 else ('#254' if at < DEPLOY_258 else '#258')


def result(raw):
    """Résultat d'un passage. Celery tronque les longs résultats au journal (« 'N...', ...]») : en cas d'échec de la
    lecture, les champs du début seulement ; le nombre de clés non rafraîchies vient de la ligne « arrêté »."""
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        found = re.search(r"'computed': (\d+)", raw)
        return {'success': "'success': True" in raw, 'skipped': "'skipped': True" in raw,
                'reason': (re.search(r"'reason': '(\w+)'", raw) or [None, None])[1],
                'computed': int(found.group(1)) if found else None}


runs, groups, stops, first = [], collections.defaultdict(list), {}, None
abandons = collections.defaultdict(list)
for line in lines:
    m = LINE.search(line)
    if not m:
        continue
    pid, at, worker, msg = m.groups()
    first = first or at
    ab = ABANDON.search(msg)
    if ab:
        abandons[(pid, worker)].append(f'{ab.group(1)}:{ab.group(2)}')
        continue
    st = STOP.search(msg)
    if st:
        stops[(pid, worker)] = int(st.group(2))
        continue
    s = SLOW.search(msg)
    if s:
        mat, region, took, stages, cut = s.groups()
        groups[(pid, worker)].append({'at': at, 'mat': mat, 'region': region, 'took': int(took),
                                      'stages': ast.literal_eval(stages) if stages else None,
                                      'cut': ast.literal_eval(cut) if cut else []})
        continue
    d = DONE.search(msg)
    if d:
        res = result(d.group(3))
        if res.get('skipped'):
            kind = 'sauté'
        elif res.get('success'):
            kind = 'complet'
        elif res.get('reason') in ('budget', 'soft_time_limit'):
            kind = res['reason']
        else:
            kind = f"échec ({str(res.get('error'))[:60]})"
        runs.append({'end': at, 'kind': kind, 'secs': float(d.group(2)), 'computed': res.get('computed'),
                     'left': stops.pop((pid, worker), 0), 'slow': groups.pop((pid, worker), []),
                     'abandoned': abandons.pop((pid, worker), [])})
        continue
    k = KILL.search(msg)
    if k:
        runs.append({'end': at, 'kind': 'tué', 'secs': float(k.group(1)), 'computed': None, 'left': None, 'slow': [],
                     'abandoned': []})
        continue
    f = FAIL.search(msg)
    if f:
        runs.append({'end': at, 'kind': f'échec ({f.group(2)[:60]})', 'secs': None, 'computed': None, 'left': None,
                     'slow': groups.pop((pid, worker), []), 'abandoned': abandons.pop((pid, worker), [])})
# Un passage tué n'écrit pas de fin : ses calculs lents restent à son processus, tué avec lui
for key, slow in list(groups.items()):
    target = next((x for x in runs if x['kind'] == 'tué' and x['end'] >= slow[-1]['at']), None)
    if target is not None:
        target['slow'] += slow
        del groups[key]
print(f'  Lignes retenues : {len(lines)} ; première : {first} ; passages terminés : {len(runs)} ; '
      f'calculs lents d’un passage en cours : {sum(len(v) for v in groups.values())}')
print('  période jour        passages complets budget souple tués sautés autres  durée méd./max (s)  '
      'non rafraîchies  calcul le plus long (s)  abandonnés')
by_day = {}
for x in runs:
    by_day.setdefault((period(x['end']), x['end'][:10]), []).append(x)
for (p, day), xs in by_day.items():
    c = collections.Counter(x['kind'] for x in xs)
    autres = len(xs) - sum(c[k] for k in ('complet', 'budget', 'soft_time_limit', 'tué', 'sauté'))
    secs = [x['secs'] for x in xs if x['secs'] is not None and x['kind'] != 'sauté']
    longest = max((s['took'] for x in xs for s in x['slow']), default=None)
    print(f"  {p:7} {day} {len(xs):8} {c['complet']:8} {c['budget']:6} {c['soft_time_limit']:6} {c['tué']:4} "
          f"{c['sauté']:6} {autres:6}  {(f'{statistics.median(secs):.0f} / {max(secs):.0f}') if secs else '-':>17}  "
          f"{sum(x['left'] or 0 for x in xs):15}  {longest if longest is not None else '-':>23}  "
          f"{sum(len(x['abandoned']) for x in xs):10}")
print('  Passages non complets :')
for x in runs:
    if x['kind'] not in ('complet', 'sauté'):
        print(f"    fin {x['end']} {x['kind']:16} durée {'-' if x['secs'] is None else round(x['secs'])} s ; "
              f"calculées {x['computed']} ; non rafraîchies {x['left']} ; abandonnés {x['abandoned'] or 0}")
print('  Calculs abandonnés à 180 s depuis la #258 :',
      [(x['end'], a) for x in runs if period(x['end']) == '#258' for a in x['abandoned']] or 'aucun')

for p in ('#253', '#254', '#258'):
    slow = [(x, s) for x in runs if period(x['end']) == p for s in x['slow']]
    print(f'\n3. Calculs de plus de 30 s, période {p} : {len(slow)}')
    times, cuts = collections.defaultdict(list), collections.Counter()
    for _, s in slow:
        for name, t in (s['stages'] or {}).items():
            times[name].append(t)
        cuts.update(s['cut'])
    for name, ts in sorted(times.items()):
        print(f'  {name:12} présente {len(ts):4} fois ; médiane {statistics.median(ts):5.1f} s ; max {max(ts):5.1f} s')
    print('  Étapes coupées (délai de 60 s) :', dict(cuts) or 'aucune')
    twice = []
    for x in runs:
        if period(x['end']) == p:
            n = collections.Counter(s['mat'] for s in x['slow'] if s['stages'] and 'medias' in s['stages'])
            twice += [(x['end'], mat, k) for mat, k in n.items() if k > 1]
    print('  Médias calculés plus d’une fois pour un matériau dans un passage :', twice or 'aucun')
    reuse = sum(1 for _, s in slow if s['stages'] is not None and 'medias' not in s['stages'])
    print(f'  Calculs lents sans étape « medias » (signal réutilisé) : {reuse} sur {len(slow)}')
    print('  Les 10 plus longs :')
    for x, s in sorted(slow, key=lambda xs: -xs[1]['took'])[:10]:
        print(f"    {s['at']} {s['mat']}:{s['region']} {s['took']} s ; étapes {s['stages']} ; coupées {s['cut']}")
PY
```

### A10 — Les huit calculs les plus longs du 08 au 11/12 : processus, journal, machine (addendum 145, § 2)

Lecture seule. À lancer avant l'arrêt du serveur : le journal et les relevés de `sar` disparaissent avec lui. Pour
chaque calcul :
- les plus longs silences du processus qui le faisait, avec la ligne d'avant et d'après : là où il attendait ;
- ce que le journal dit au même moment : yfinance, délais d'étape, erreurs, quotas (429), mémoire ;
- les autres tâches Celery de plus de 60 s en cours ;
- la charge de la machine relevée par `sar`, si le paquet sysstat est installé.

Puis l'état de la mémoire et les arrêts du noyau pour manque de mémoire depuis le 07/12. La logique est essayée sur
doublures (faux journal) : elle prouve le découpage, pas les données.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (addendum 145) : les huit calculs de 360 à 1 103 s relevés par A9 le 12/12/2026. Rien n'est écrit.
# Pour chacun : 1. la trace du processus qui le calculait (ses plus longs silences, avec la ligne d'avant et d'après :
# là où il attendait) ; 2. ce que le journal dit pendant ce temps (yfinance, délais d'étape, erreurs, mémoire) ;
# 3. les autres tâches Celery de plus de 60 s en cours au même moment ; 4. la charge de la machine (sar, s'il existe).
# Enfin l'état de la mémoire et les arrêts du noyau pour manque de mémoire depuis le 07/12.
import collections, os, re, shutil, subprocess
from datetime import datetime, timedelta

W = [('2026-12-08 10:06:29', '2026-12-08 10:15:59', 'TITANIUM', 'AMERICAS', '570 s, 0,1 s dans les étapes'),
     ('2026-12-08 18:06:32', '2026-12-08 18:15:01', 'ARSENIC', 'ASIAPAC', '509 s, 0,4 s dans les étapes'),
     ('2026-12-09 01:08:59', '2026-12-09 01:21:14', 'LANTHANUM', 'EU27', '735 s, prix 612 s non coupé'),
     ('2026-12-10 13:14:20', '2026-12-10 13:29:27', 'TUNGSTEN', 'AMERICAS', 'EU27 361 s puis AMERICAS 546 s'),
     ('2026-12-10 16:03:21', '2026-12-10 16:19:36', 'HAFNIUM', 'EU27', '975 s, prix 239 s et commerce 154 s coupés'),
     ('2026-12-10 19:03:39', '2026-12-10 19:17:14', 'NEODYMIUM', 'EU27', '815 s, 38 s dans les étapes'),
     ('2026-12-11 06:03:46', '2026-12-11 06:22:09', 'SILICON', 'EU27', '1 103 s, passage tué'),
     ('2026-12-11 07:01:52', '2026-12-11 07:14:36', 'GALLIUM', 'EU27', '764 s, gouvernance coupée')]
F = '%Y-%m-%d %H:%M:%S'
TS = re.compile(r'^(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)\S*\s+\S+\s+([^\s\[]+)\[(\d+)\]:\s?(.*)$')
NOTE = {'yfinance': re.compile(r'YFINANCE|yfinance|yFinance', re.I),
        'délai d’étape': re.compile(r'\[FLUX\] étape'),
        'erreur': re.compile(r'Erreur analyse|Erreur calcul risque|Traceback|raised unexpected'),
        'quota (429, rate limit)': re.compile(r'\b429\b|Too Many Requests|rate.?limit', re.I),
        'mémoire': re.compile(r'out of memory|oom|MemoryError|Cannot allocate', re.I),
        'limite de temps': re.compile(r'time limit')}
DONE = re.compile(r'Task ([\w.]+)\[[\w-]+\] succeeded in ([\d.]+)s')


def journal(since, until, grep=None):
    cmd = f"journalctl --since '{since}' --until '{until}' --no-pager -o short-iso 2>/dev/null"
    if grep:
        cmd += f" | grep -E '{grep}'"
    out = []
    for line in subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.splitlines():
        m = TS.match(line)
        if m:
            day, hms, proc, pid, msg = m.groups()
            out.append((datetime.strptime(f'{day} {hms}', F), proc, pid, msg))
    return out


for start, end, mat, region, what in W:
    t0, t1 = datetime.strptime(start, F), datetime.strptime(end, F)
    lines = journal((t0 - timedelta(seconds=60)).strftime(F), (t1 + timedelta(seconds=5)).strftime(F))
    print(f'\n=== {mat}:{region} du {start} au {end[11:]} ({what}) : {len(lines)} lignes au journal, tous processus')
    pid = next((p for t, _, p, msg in lines if f'flux:risk:{mat}:{region} : calcul lent' in msg), None)
    own = [(t, msg) for t, _, p, msg in lines if p == pid and t >= t0] if pid else []
    print(f'  Processus du calcul : {pid or "introuvable"} ; ses lignes pendant le calcul : {len(own)}')
    gaps = sorted(((own[i + 1][0] - own[i][0]).total_seconds(), i) for i in range(len(own) - 1))[-3:]
    for g, i in sorted(gaps, key=lambda x: x[1]):
        if g >= 30:
            print(f'  silence de {g:.0f} s :')
            print(f'     avant {own[i][0]:%H:%M:%S} {own[i][1][:230]}')
            print(f'     après {own[i + 1][0]:%H:%M:%S} {own[i + 1][1][:230]}')
    counts = collections.Counter(k for t, _, _, msg in lines if t >= t0 for k, rx in NOTE.items() if rx.search(msg))
    print('  Au journal pendant le calcul (tous processus) :', dict(counts) or 'rien de ces catégories')
    for k in ('yfinance', 'quota (429, rate limit)', 'mémoire', 'erreur'):
        ex = [f'{t:%H:%M:%S} {proc}[{p}] {msg[:200]}' for t, proc, p, msg in lines if t >= t0 and NOTE[k].search(msg)]
        for e in ex[:3]:
            print(f'     {k} : {e}')
    later = journal(start, (t1 + timedelta(hours=3)).strftime(F), grep='succeeded in')
    busy = []
    for t, _, p, msg in later:
        d = DONE.search(msg)
        if d and float(d.group(2)) >= 60 and 'precompute_flux_risk' not in d.group(1):
            s = t - timedelta(seconds=float(d.group(2)))
            if s < t1 and t > t0:
                busy.append(f'{d.group(1).rsplit(".", 1)[-1]} ({s:%H:%M}–{t:%H:%M}, {float(d.group(2)):.0f} s)')
    print(f'  Autres tâches de plus de 60 s en cours au même moment : {len(busy)}', busy[:12])
    if shutil.which('sar'):
        for base in ('/var/log/sysstat', '/var/log/sa'):
            f = f'{base}/sa{t0:%d}'
            if os.path.exists(f):
                for opt, label in (('-u', 'processeur (%steal : temps pris par l’hébergeur)'), ('-q', 'charge'),
                                   ('-W', 'échanges avec le swap'), ('-r', 'mémoire')):
                    out = subprocess.run(['sar', opt, '-f', f, '-s', (t0 - timedelta(minutes=10)).strftime('%H:%M:%S'),
                                          '-e', (t1 + timedelta(minutes=10)).strftime('%H:%M:%S')],
                                         capture_output=True, text=True).stdout.splitlines()
                    print(f'  sar {opt}, {label} :')
                    for row in out[2:]:
                        if row.strip():
                            print('     ', row)
                break
if not shutil.which('sar'):
    print('\nsar absent (paquet sysstat non installé) : pas de relevé de la charge passée de la machine.')
print('\n=== Machine maintenant')
for cmd in ('nproc', 'uptime', 'free -m', 'swapon --show'):
    print(f'$ {cmd}\n' + subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.rstrip())
oom = subprocess.run("journalctl -k --since '2026-12-07' --no-pager 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process'",
                     shell=True, capture_output=True, text=True).stdout.splitlines()
print(f'Arrêts du noyau pour manque de mémoire depuis le 07/12 : {len(oom)}', *oom[-8:], sep='\n  ')
PY
```


### A11 — Âge des cours réutilisés et mémoire des processus Celery (addendum 145, § 8)

Lecture seule. Elle donne l'âge et la mémoire résidente des processus Celery, puis, depuis le redémarrage du 11/12
(16:16 CET), par jour et par processus, les collectes de prix faites par un appel, celles servies entièrement par la
mémoire et celles sans aucun prix. Avant la correction, une collecte « servie par la mémoire » reprenait des cours
obtenus au premier passage du processus, sans date. Logique essayée sur un faux journal.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
# Lecture seule (addendum 145, § 8) : les cours réutilisés sans date par la collecte des risques des matériaux. Rien
# n'est écrit. Avant la correction, un cours (ou son échec) restait en mémoire autant que vivait le processus Celery.
# 1. Processus Celery : âge et mémoire. 2. Journal depuis le redémarrage du 11/12 (16:16 CET), par jour et par
# processus : collectes de prix faites par un appel, servies entièrement par la mémoire, ou sans aucun prix.
import collections, re, subprocess
rows = subprocess.run(['ps', '-eo', 'pid,ppid,etimes,rss,args', '--sort=-rss'], capture_output=True,
                      text=True).stdout.splitlines()[1:]
ps = [r for r in rows if len(r.split(None, 4)) == 5 and r.split(None, 4)[4].split()[0].endswith(('python', 'python3', 'celery'))
      and 'celery' in r and ('worker' in r or 'beat' in r)]
print('1. Processus Celery, les 15 plus gros (âge en heures, mémoire résidente en Mo) :')
for line in ps[:15]:
    pid, ppid, et, rss, args = line.split(None, 4)
    print(f'  {pid:>8} parent {ppid:>8}  âge {int(et) / 3600:7.1f} h  {int(rss) / 1024:7.0f} Mo  {args[:100]}')
cmd = ("journalctl --since '2026-12-11 16:16' --no-pager -o short-iso 2>/dev/null | "
       "grep -E 'Prix récupérés pour|Aucune données pour les tickers fournis'")
lines = subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.splitlines()
TS = re.compile(r'^(\d{4}-\d\d-\d\d)T(\d\d:\d\d)\S*\s+\S+\s+[^\s\[]+\[(\d+)\]:')
OK = re.compile(r'Prix récupérés pour (\d+) tickers \((\d+) fetchés, (\d+) cache\)')
days, pids = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
for line in lines:
    m = TS.match(line)
    if not m:
        continue
    day, hm, pid = m.groups()
    ok = OK.search(line)
    kind = ('sans aucun prix' if not ok else 'par un appel' if int(ok.group(2)) > 0 else 'servie par la mémoire')
    days[day][kind] += 1
    pids[pid][kind] += 1
    pids[pid]['dernière'] = 0
    pids[pid]['_last'] = f'{day} {hm}'
print(f'\n2. Collectes de prix au journal depuis le 11/12 16:16 : {len(lines)}')
for day, c in sorted(days.items()):
    print(f'  {day} : {dict(c)}')
print('  Par processus (première et dernière collecte vues au journal) :')
first = {}
for line in lines:
    m = TS.match(line)
    if m:
        first.setdefault(m.group(3), f'{m.group(1)} {m.group(2)}')
for pid, c in sorted(pids.items(), key=lambda kv: first[kv[0]]):
    print(f"    {pid:>8} de {first[pid]} à {c['_last']} : par un appel {c['par un appel']}, servies par la mémoire "
          f"{c['servie par la mémoire']}, sans aucun prix {c['sans aucun prix']}")
PY
```


### A12 — État de la sauvegarde hors serveur (audit de la carte, partie 27)

Lecture seule. Relevé du 12/12 : addendum 145, § 9.

```bash
# A12 — État de la sauvegarde hors serveur (audit de la carte, partie 27 : restic chiffré, minuterie de 03:51).
# Lecture seule : rien n'est sauvegardé ni écrit. Aucune phrase secrète, aucun jeton n'est affiché.
echo '=== Minuterie et dernier passage'
systemctl list-timers geopol-backup.timer --no-pager 2>&1 | head -4
systemctl status geopol-backup.service --no-pager -n 6 2>&1 | sed -n 1,14p
echo '=== Destination (hors serveur seulement si elle commence par rclone:, s3: ou sftp:)'
grep -E '^RESTIC_REPOSITORY=' /etc/geopol-backup.env 2>&1
echo '=== Âge de chaque dernier succès'
cd /var/www/geopol && set -a && . /etc/geopol-backup.env && set +a && .venv/bin/python3 -m Flask.modules.backup.offsite status
echo '=== Place sur la destination (Google Drive)'
case "$RESTIC_REPOSITORY" in rclone:*) r="${RESTIC_REPOSITORY#rclone:}"; rclone about "${r%%:*}:" 2>&1 | head -6;; *) du -sh "$RESTIC_REPOSITORY" 2>&1;; esac
```

### A13 — Inventaire pour la procédure de redémarrage

Lecture seule ; aucune valeur de `.env` n'est affichée, les valeurs de type clé ou jeton des tâches cron sont masquées.

```bash
# A13 — Inventaire pour la procédure de redémarrage (lecture seule ; aucune valeur de .env n'est affichée).
echo '=== Services (état)'
systemctl list-units --type=service --all --no-pager --plain | grep -Ei 'geopol|celery|gunicorn|llama|nginx|postgres|redis'
echo '=== Unités et minuteries activées au démarrage'
systemctl list-unit-files --no-pager --plain | grep -Ei 'geopol|celery|gunicorn|llama|nginx|postgres|redis'
echo '=== Ordre de démarrage (After= utiles)'
for u in $(systemctl list-unit-files --no-pager --plain | awk '/geopol|celery|gunicorn|llama/ {print $1}'); do
  echo "  $u : $(systemctl show -p After --value "$u" | tr ' ' '\n' | grep -Ei 'postgres|redis|network-online|geopol|celery|llama' | tr '\n' ' ')"
done
echo '=== Files Celery de chaque worker (-Q) et concurrence (-c)'
for u in $(systemctl list-unit-files --no-pager --plain | awk '/geopol|celery/ && /service/ {print $1}'); do
  systemctl show -p ExecStart --value "$u" 2>/dev/null | grep -oE '(-Q|--queues|-c|--concurrency|--max-tasks-per-child|--max-memory-per-child|-P|--pool)[ =][^ ;]+' | tr '\n' ' ' | sed "s/^/  $u : /"; echo
done
echo '=== Tâches cron (valeurs de type clé ou jeton masquées)'
crontab -l 2>/dev/null | grep -v '^#' | sed -E 's/((key|token|pass|password|secret)=)[^ &]*/\1***/Ig'
echo '=== Versions'
lsb_release -ds 2>/dev/null; /var/www/geopol/.venv/bin/python3 --version; psql --version; redis-server --version | cut -c1-60
nginx -v 2>&1; restic version 2>/dev/null; rclone version 2>/dev/null | head -1
echo '=== Modèle local du service llama (chemin seulement)'
systemctl show -p ExecStart --value llama-assistant.service 2>/dev/null | grep -oE '(-m|--model) [^ ;]+'
echo '=== Disque et gros dossiers de l application (plus de 200 Mo, hors .venv)'
df -h / | sed 1d
du -m --max-depth=3 /var/www/geopol 2>/dev/null | awk '$1>200' | grep -v '/\.venv' | sort -rn | head -15
```

### E1 — Dernier export du Trade-Bot (décidé par l'auteur le 12/12, à lancer le 14/12 après 22:00 CET)

`bash fichier.sh estimer` (lecture seule : volumes, place libre), puis `bash fichier.sh exporter` (écrit l'export dans
`/var/backups/geopol-export`). C'est la commande du 01/12 (addendum 134), plus la table `tradebot_sector_book` et les
courbes de valeur des trois livres (listes Redis). Essayée sur doublures (fausse base, faux Redis).

```bash
# Dernier export du Trade-Bot avant l'expiration du serveur (12/12/2026, addendum 145) : la commande du 01/12 (addendum
# 134), plus le livre « secteurs » (table tradebot_sector_book) et les courbes de valeur des livres (listes Redis).
#   bash commande_export_revue_tradebot.sh estimer    lecture seule : volumes, taille estimée, place libre (rien n'est écrit)
#   bash commande_export_revue_tradebot.sh exporter   écrit l'export dans EXPORT_DIR (défaut /var/backups/geopol-export)
# Lectures en session PostgreSQL en lecture seule, SQLite ouvert en lecture seule, Redis en lecture (GET, HGETALL).
# Aucune table de comptes, aucune variable d'environnement, aucun secret n'est exporté.
MODE="${1:-estimer}"
cd /var/www/geopol && set -a && . ./.env && set +a && EXPORT_MODE="$MODE" .venv/bin/python3 - <<'PY'
import csv, gzip, hashlib, json, os, shutil, sqlite3, sys, tarfile
from datetime import datetime, timezone
import psycopg2

MODE = os.environ.get('EXPORT_MODE', 'estimer')
if MODE not in ('estimer', 'exporter'):
    sys.exit("Mode inconnu : « estimer » ou « exporter »")
PART_MB = int(os.environ.get('EXPORT_PART_MB', '20'))          # taille des morceaux à joindre
ROOT = os.environ.get('EXPORT_DIR', '/var/backups/geopol-export')
# Cours : l'archive remonte à 1998 (moteur de motifs), donnée publique que l'on peut retélécharger ; la revue n'a besoin que de
# la période des signaux et d'un recul pour la volatilité et les comparaisons entre actifs
from datetime import date
PRICES_SINCE = date.fromisoformat(os.environ.get('EXPORT_PRICES_SINCE', '2025-01-01')).isoformat()
GZIP_RATIO = 0.25          # ordre de grandeur prudent (JSON chargé de nombres) ; la taille réelle s'affiche à l'export

# Tables PostgreSQL : (nom du fichier, requête). Tout le Trade-Bot, les clôtures, les événements des signaux faibles.
PG = [
    ('tradebot_v2_observations', 'SELECT * FROM tradebot_v2_observations ORDER BY id'),
    ('tradebot_recommendations', 'SELECT * FROM tradebot_recommendations ORDER BY id'),
    ('tradebot_trades', 'SELECT * FROM tradebot_trades ORDER BY id'),
    ('tradebot_audit_log', 'SELECT * FROM tradebot_audit_log ORDER BY id'),
    ('tradebot_pending_orders', 'SELECT * FROM tradebot_pending_orders ORDER BY id'),
    ('tradebot_portfolio', 'SELECT * FROM tradebot_portfolio ORDER BY id'),
    ('tradebot_decision_episodes', 'SELECT * FROM tradebot_decision_episodes ORDER BY id'),
    ('tradebot_causal_reliability', 'SELECT * FROM tradebot_causal_reliability ORDER BY chain_id'),
    ('tradebot_sector_book', 'SELECT * FROM tradebot_sector_book ORDER BY id'),
    ('series_archive_prices', "SELECT source, key, ts, granularity, value FROM series_archive "
                              f"WHERE source = 'prices:yfinance' AND ts >= '{PRICES_SINCE}' ORDER BY key, ts"),
    ('signal_events', 'SELECT * FROM signal_events ORDER BY day, metric, subject'),
]
SQLITE = [('oracle_events', 'SELECT * FROM events ORDER BY id'),
          ('oracle_event_signals', 'SELECT * FROM event_signals ORDER BY id')]
REDIS = ['tradebot:inertia:base', 'omega:directions', 'omega:network_graph', 'tradebot:omega:bulletin',
         'tradebot:v2:stats', 'tradebot:v2:convictions', 'tradebot:v2:smooth', 'tradebot:portfolio:state',
         'tradebot:portfolio:equity_history', 'tradebot:portfolio:v2:equity_history',
         'tradebot:portfolio:sectors:equity_history']

from Flask.oracle.oracle_db import DB_PATH as ORACLE_DB
from Flask.utils.redis_cache import redis_conn

def mb(n):
    return f"{n / 1e6:,.1f} Mo".replace(',', ' ')

pg = psycopg2.connect(os.environ['DATABASE_URL'])
pg.set_session(readonly=True)
cur = pg.cursor()
lite =sqlite3.connect(f'file:{ORACLE_DB}?mode=ro', uri=True) if os.path.exists(ORACLE_DB) else None
rc = redis_conn()

def redis_value(key):
    kind = rc.type(key)
    kind = kind.decode() if isinstance(kind, bytes) else kind
    dec = lambda v: v.decode() if isinstance(v, bytes) else v
    if kind == 'string':
        return dec(rc.get(key))
    if kind == 'hash':
        return {dec(k): dec(v) for k, v in rc.hgetall(key).items()}
    if kind == 'list':                                           # courbes de valeur : du plus récent au plus ancien
        return [dec(v) for v in rc.lrange(key, 0, -1)]
    return None

if MODE == 'estimer':
    L, total = [f"Estimation du {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC (rien n'est écrit)", ''], 0
    for name, sql in PG:
        try:
            cur.execute(f'SELECT count(*), COALESCE(sum(octet_length(t::text)), 0) FROM ({sql}) t')   # nosec B608
            n, raw = cur.fetchone()
        except Exception as exc:
            pg.rollback()
            L.append(f"  {name:30s} illisible : {exc}".rstrip()); continue
        total += raw
        L.append(f"  {name:30s} {n:>10,} lignes  {mb(raw):>12s} en texte".replace(',', ' '))
    for name, sql in SQLITE:
        if lite is None:
            L.append(f"  {name:30s} base SQLite absente ({ORACLE_DB})"); continue
        rows = lite.execute(sql).fetchall()
        raw = sum(len(json.dumps(list(r), ensure_ascii=False, default=str)) for r in rows)
        total += raw
        L.append(f"  {name:30s} {len(rows):>10,} lignes  {mb(raw):>12s} en texte".replace(',', ' '))
    for key in REDIS:
        v = redis_value(key)
        raw = len(json.dumps(v, ensure_ascii=False)) if v is not None else 0
        total += raw
        L.append(f"  redis {key:24s} {'absent' if v is None else mb(raw)}")
    probe = ROOT
    while not os.path.isdir(probe):                              # dossier existant le plus proche (rien n'est créé)
        probe = os.path.dirname(probe.rstrip('/')) or '/'
    free = shutil.disk_usage(probe).free
    gz = total * GZIP_RATIO
    L += ['', f"Total en texte : {mb(total)} ; compressé, de l'ordre de {mb(gz)} ; en morceaux de {PART_MB} Mo : "
              f"environ {max(1, int(gz / (PART_MB * 1e6)) + 1)}",
          f"Place libre sous {probe} : {mb(free)} ; il en faut environ {mb(2 * gz)} (fichiers puis archive)",
          f"Écriture possible : {'oui' if os.access(probe, os.W_OK) else 'NON (changer EXPORT_DIR)'}"]
    print('\n'.join(L))
    sys.exit(0)

# ── Export ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
out = os.path.join(ROOT, f'revue_tradebot_{stamp}')
os.makedirs(out)                                                 # échoue si l'export de cette seconde existe déjà
manifest ={'exported_at': datetime.now(timezone.utc).isoformat(), 'files': {}, 'deploy': None, 'sources': None}

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def record(name, path, rows, query, unit='lignes'):
    manifest['files'][os.path.basename(path)] = {'rows': rows, 'bytes': os.path.getsize(path), 'sha256': sha256(path),
                                                 'query': query}
    print(f"  {os.path.basename(path):40s} {rows:>10,} {unit:6s}  {mb(os.path.getsize(path)):>10s}".replace(',', ' '))

for name, sql in PG:
    path = os.path.join(out, name + '.csv.gz')
    try:
        with gzip.open(path, 'wt', encoding='utf-8', newline='') as f:
            cur.copy_expert(f'COPY ({sql}) TO STDOUT WITH CSV HEADER', f)                         # nosec B608
        record(name, path, cur.rowcount, sql)
    except Exception as exc:
        pg.rollback()
        manifest['files'][name] = {'error': str(exc)}
        print(f"  {name:40s} ÉCHEC : {exc}".rstrip())
cur.execute("""SELECT source, count(*), count(DISTINCT key), min(ts), max(ts) FROM series_archive GROUP BY source
               ORDER BY source""")
manifest['sources'] = [dict(zip(('source', 'rows', 'keys', 'first', 'last'), r)) for r in cur.fetchall()]
for name, sql in SQLITE:
    path = os.path.join(out, name + '.csv.gz')
    if lite is None:
        manifest['files'][name] = {'error': f'base SQLite absente ({ORACLE_DB})'}; continue
    c = lite.execute(sql)
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow([d[0] for d in c.description])
        n = 0
        for row in c:
            w.writerow(row); n += 1
    record(name, path, n, sql)
snapshot = {key: redis_value(key) for key in REDIS}
from Flask.modules.tradebot.config import get_tracked_assets
snapshot['_tracked_assets'] = get_tracked_assets()
path = os.path.join(out, 'redis_et_registre.json.gz')
with gzip.open(path, 'wt', encoding='utf-8') as f:
    json.dump(snapshot, f, ensure_ascii=False, default=str)
record('redis', path, len(snapshot), 'GET / HGETALL / LRANGE ' + ', '.join(REDIS) + ' ; config.get_tracked_assets()', 'clés')
deploys = '/var/backups/geopol-deploy'
if os.path.isdir(deploys):
    manifest['deploy'] = (sorted(os.listdir(deploys)) or [None])[-1]
with open(os.path.join(out, 'manifest.json'), 'w', encoding='utf-8') as f:
    json.dump(manifest, f, ensure_ascii=False, indent=1, default=str)
pg.close()

tar_path = out + '.tar'
with tarfile.open(tar_path, 'w') as t:
    t.add(out, arcname=os.path.basename(out))
size, digest = os.path.getsize(tar_path), sha256(tar_path)
parts, step = [], PART_MB * 1024 * 1024
with open(tar_path, 'rb') as f:
    i = 1
    while chunk := f.read(step):
        part = f'{tar_path}.part{i:02d}'
        with open(part, 'wb') as p:
            p.write(chunk)
        parts.append(part); i += 1
os.remove(tar_path)
failed = [k for k, v in manifest['files'].items() if 'error' in v]
print(f"\nÉchecs : {', '.join(failed) if failed else 'aucun'} (détail dans manifest.json)")
print(f"Archive : {os.path.basename(tar_path)} ({mb(size)}), sha256 {digest}")
print(f"Morceaux ({len(parts)}, {PART_MB} Mo au plus) :")
print('\n'.join('  ' + p for p in parts))
print(f"Dossier non archivé (à garder sur le serveur jusqu'à confirmation) : {out}")
print(f"Reconstitution : cat {os.path.basename(tar_path)}.part* > {os.path.basename(tar_path)} && sha256sum "
      f"{os.path.basename(tar_path)}")
PY
```

### V1 — Dernière sauvegarde contrôlée et test de restauration (le dernier soir)

Écrit un instantané de plus dans le dépôt restic, et une base jetable `geopol_restore_test`, supprimée à la fin. Le test
de restauration ne se lance qu'avec 17 Go libres sous `/var/tmp`.

```bash
# V1 — Dernière sauvegarde hors serveur, contrôlée, le dernier soir (audit de la carte, parties 27.3 et 27.4).
# À lancer APRÈS le dernier export du Trade-Bot et les derniers relevés, quand plus rien n'est à écrire.
# Écrit : un instantané de plus dans le dépôt restic (Google Drive) ; une base jetable geopol_restore_test, supprimée à
# la fin. Le test de restauration demande environ trois fois la taille du dump (5,5 Go le 11/12) de place libre.
set -e
cd /var/www/geopol && set -a && . ./.env && . /etc/geopol-backup.env && set +a
echo "=== Place libre"; df -h /var/tmp /var/lib/postgresql | sed 1d
echo "=== Dernier passage de sauvegarde (attend sa fin)"; date
systemctl start geopol-backup.service
.venv/bin/python3 -m Flask.modules.backup.offsite status
echo "=== Vérification du dépôt (5 % relus, dernier dump restauré dans un fichier)"
.venv/bin/python3 -m Flask.modules.backup.offsite verify
echo "=== Test de restauration dans une base jetable"
free_kb=$(df -Pk /var/tmp | awk 'NR==2 {print $4}')
if [ "$free_kb" -lt 17000000 ]; then echo "Moins de 17 Go libres sous /var/tmp : test de restauration non lancé."; exit 0; fi
install -d -m 700 /var/tmp/restauration
restic --repo "$RESTIC_REPOSITORY" --password-file "$RESTIC_PASSWORD_FILE" dump --tag postgres latest \
  /var/tmp/geopol-backup/geopol.sql > /var/tmp/restauration/geopol.sql
sudo -u postgres createdb geopol_restore_test
sudo -u postgres psql -v ON_ERROR_STOP=1 -q -d geopol_restore_test < /var/tmp/restauration/geopol.sql
echo "series_archive restaurée : $(sudo -u postgres psql -d geopol_restore_test -Atc 'SELECT count(*) FROM series_archive')"
echo "series_archive vivante   : $(psql "$DATABASE_URL" -Atc 'SELECT count(*) FROM series_archive')"
echo "tradebot_audit_log restauré / vivant : $(sudo -u postgres psql -d geopol_restore_test -Atc 'SELECT count(*) FROM tradebot_audit_log') / $(psql "$DATABASE_URL" -Atc 'SELECT count(*) FROM tradebot_audit_log')"
sudo -u postgres dropdb geopol_restore_test && rm -rf /var/tmp/restauration
echo "=== Fin : $(date)"
```


### A14 — Ce que la sauvegarde hors serveur ne contient pas (addendum 145, § 11)

Lecture seule. Relevé du 12/12 : addendum 145, § 11.

```bash
# A14 — Ce que la sauvegarde hors serveur ne contient pas (lecture seule). Elle prend PostgreSQL, instance/*.db,
# Flask/instance/*.db, Redis, et en configuration : /etc/systemd/system/*geopol*, *celery*, /etc/nginx/sites-available/*,
# .env. Le reste du dossier de l'application n'est ni sauvegardé ni dans Git (le site n'est pas un dépôt).
cd /var/www/geopol
echo '=== Unités systemd hors du motif sauvegardé (chemin du fichier)'
for u in ds-agent llama-assistant llama postgres_exporter redis_exporter geopol-celery-exporter; do
  echo "  $u : $(systemctl show -p FragmentPath --value $u.service 2>/dev/null)"
done
echo '=== Fichiers de configuration du système, présents ou non'
ls -l /etc/redis/redis.conf /etc/postgresql/16/main/postgresql.conf /etc/postgresql/16/main/pg_hba.conf \
      /etc/nginx/sites-enabled/ /etc/letsencrypt/live/ /etc/cron.daily/geopol-pgdump 2>&1 | sed 's/^/  /'
echo '=== Premier niveau de l application (Mo, hors .venv)'
du -m --max-depth=1 . 2>/dev/null | grep -v '\./\.venv' | sort -rn | head -25
echo '=== static/data (fichiers)'
ls -la --time-style=+%Y-%m-%d static/data | head -15
f=static/data/basemap.pmtiles; [ -e "$f" ] && python3 -c "import sys; b=open(sys.argv[1],'rb').read(127); print('  PMTiles', b[:7], 'version', b[7], 'zoom', b[100], '-', b[101])" "$f"
echo '=== instance/ et Flask/instance/ hors bases .db : les 20 plus gros fichiers'
find instance Flask/instance -type f ! -name '*.db' ! -name '*.db-wal' ! -name '*.db-shm' -printf '%s %TY-%Tm-%Td %p\n' 2>/dev/null \
  | sort -rn | head -20 | awk '{printf "  %8.1f Mo  %s  %s\n", $1/1048576, $2, $3}'
echo '=== Sous-dossiers de instance/ (Mo)'
du -m --max-depth=1 instance Flask/instance 2>/dev/null | sort -rn | head -15
echo '=== SOURCES et Flask/security_governance/bulk_data (Mo)'
du -m --max-depth=1 SOURCES Flask/security_governance/bulk_data 2>/dev/null | sort -rn | head -12
echo '=== Modèles de llama.cpp'
ls -la --time-style=+%Y-%m-%d llama.cpp/models | head -12
echo '=== Données de la surveillance (Prometheus, Grafana)'
du -sh /var/lib/prometheus /var/lib/grafana monitoring/data monitoring/prometheus* 2>/dev/null
```

### X1 — Ajouts à la sauvegarde hors serveur (fait le 12/12 ; modèle pour en ajouter d'autres)

Écrit une copie de `/etc/geopol-backup.env`, deux listes de paquets dans `backups/`, et la ligne `GEOPOL_BACKUP_EXTRA`.
Pour ajouter plus tard `SOURCES` ou `bulk_data` : modifier cette ligne à la main, en ajoutant
`:/var/www/geopol/SOURCES` ou `:/var/www/geopol/Flask/security_governance/bulk_data`, puis relancer
`offsite check`.

```bash
# X1 — Ajouts à la sauvegarde hors serveur (addendum 145) : configuration hors des motifs, données uniques.
# Écrit : une copie de /etc/geopol-backup.env, deux listes de paquets dans backups/, une ligne GEOPOL_BACKUP_EXTRA à la fin
# de /etc/geopol-backup.env. Rien n'est envoyé : le prochain passage de sauvegarde (cette nuit, ou à la main) les prendra.
set -e
cd /var/www/geopol
cp -a /etc/geopol-backup.env /etc/geopol-backup.env.avant-20261212
.venv/bin/pip freeze > backups/pip_freeze_20261212.txt          # paquets Python réels du serveur (pour reconstruire .venv)
apt-mark showmanual > backups/apt_manuel_20261212.txt             # paquets système installés à la main
if grep -q '^GEOPOL_BACKUP_EXTRA=' /etc/geopol-backup.env; then
  echo "GEOPOL_BACKUP_EXTRA existe déjà dans /etc/geopol-backup.env : rien n'est ajouté, à fusionner à la main"; exit 1
fi
cat >> /etc/geopol-backup.env <<'EOF'
# Ajouts du 12/12/2026 (addendum 145) : unités et configuration hors des motifs sauvegardés ; données uniques de
# l'application (mémoire froide d'OMEGA, rapports, exports LoRA, sauvegardes des marquages Q1a et Q25, dossier data).
GEOPOL_BACKUP_EXTRA=/etc/systemd/system/ds-agent.service:/etc/systemd/system/llama-assistant.service:/etc/systemd/system/llama.service:/etc/systemd/system/postgres_exporter.service:/etc/systemd/system/redis_exporter.service:/etc/nginx/sites-enabled/geopol:/etc/postgresql/16/main/postgresql.conf:/etc/postgresql/16/main/pg_hba.conf:/etc/redis/redis.conf:/etc/letsencrypt:/var/www/geopol/monitoring/prometheus.yml:/var/lib/grafana/grafana.db:/var/www/geopol/backups/pip_freeze_20261212.txt:/var/www/geopol/backups/apt_manuel_20261212.txt:/var/www/geopol/static/data/countries.geojson:/var/www/geopol/static/data/countries_simplified.geojson:/var/www/geopol/instance/omega_archive:/var/www/geopol/instance/reports:/var/www/geopol/instance/lora_exports:/var/www/geopol/instance/omega_q1a_20261211T153345Z:/var/www/geopol/Flask/instance/ports_q25_20261211T153401Z:/var/www/geopol/data
EOF
echo "=== Contrôle : chemins de la ligne ajoutée"
set -a && . /etc/geopol-backup.env && set +a
echo "$GEOPOL_BACKUP_EXTRA" | tr ':' '\n' | while read -r p; do
  if [ -e "$p" ]; then printf '  %-70s %s\n' "$p" "$(du -sh "$p" 2>/dev/null | cut -f1)"; else printf '  %-70s ABSENT\n' "$p"; fi
done
echo "=== Contrôles préalables de la sauvegarde"
.venv/bin/python3 -m Flask.modules.backup.offsite check
```


### X2 — `SOURCES` et `bulk_data` dans la sauvegarde (décidée le 14/12, addendum 145, § 14)

Écrit une copie de `/etc/geopol-backup.env`, puis ajoute deux chemins à la ligne `GEOPOL_BACKUP_EXTRA` ; ne refait rien
si l'ajout est déjà là. Attendu : les deux noms affichés, puis « Contrôles préalables : OK ».

```bash
set -e
cp -a /etc/geopol-backup.env /etc/geopol-backup.env.avant-x2-20261214
if grep -q '^GEOPOL_BACKUP_EXTRA=.*SOURCES' /etc/geopol-backup.env; then echo 'déjà ajouté'; else
  sed -i '/^GEOPOL_BACKUP_EXTRA=/ s#$#:/var/www/geopol/SOURCES:/var/www/geopol/Flask/security_governance/bulk_data#' /etc/geopol-backup.env; fi
grep -o 'SOURCES\|bulk_data' /etc/geopol-backup.env
cd /var/www/geopol && set -a && . /etc/geopol-backup.env && set +a && .venv/bin/python3 -m Flask.modules.backup.offsite check
```

---

### A15 — Recensement fonctionnel du serveur (audit fonctionnel, 16/12/2026 ; à lancer avant l'arrêt du 21/12)

Lecture seule. Écrit un rapport dans `/var/backups/geopol-export/recensement_A15_<date>.txt`, à transmettre en pièce jointe ; affiche un résumé. Voir `Flask/AUDIT_FONCTIONNEL_2026-12.md`, § 1. Essayé en local sur des doublures : journal factice, base PostgreSQL de test, base SQLite de test, serveur HTTP local. Ces essais ne prouvent que la logique.

```bash
# A15 — Recensement fonctionnel du serveur (audit fonctionnel de tout le logiciel, 16/12/2026). LECTURE SEULE.
# Écrit le rapport complet dans /var/backups/geopol-export/recensement_A15_<date>.txt (à transmettre en pièce jointe) et
# en affiche le résumé. Rien d'autre n'est écrit :
#   - journal des workers et du planificateur : lecture (journalctl), 48 dernières heures ;
#   - PostgreSQL : session en lecture seule, chaque requête bornée à 4 s ;
#   - Redis : SCAN, TTL, TYPE, STRLEN et GET (chaînes de moins de 5 Mo) ;
#   - SQLite : bases de instance/ et Flask/instance/ ouvertes en lecture seule ;
#   - pages : GET des pages publiques du site, comme un visiteur (aucune API, aucune action).
# Les adresses électroniques, jetons et paramètres secrets des messages d'erreur sont masqués.
# Durée attendue : quelques minutes.
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import collections, json, os, re, sqlite3, subprocess, time, urllib.request, ssl
from datetime import datetime, timezone

NOW = datetime.now(timezone.utc)
PREF = ['created_at', 'collected_at', 'fetched_at', 'published_at', 'scanned_at', 'observed_at', 'recorded_at', 'ts',
        'timestamp', 'updated_at', 'date', 'event_date']
OUT = f"/var/backups/geopol-export/recensement_A15_{NOW:%Y%m%d-%H%M%S}.txt"
os.makedirs(os.path.dirname(OUT), exist_ok=True)
lines = []
def say(*a):
    lines.append(' '.join(str(x) for x in a))

EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
SECRET = re.compile(r'(?i)((?:api[_-]?key|apikey|token|access_token|secret|password|passwd|pwd|key|auth)=)[^&\s\'"]+')
BEARER = re.compile(r'(?i)(bearer\s+)\S+')
LONGTOK = re.compile(r'\b[A-Za-z0-9_\-]{32,}\b')
CRED = re.compile(r'://[^/\s:@]+:[^/\s@]+@')
def mask(s, n=200):
    s = str(s)
    s = CRED.sub('://<identifiants>@', s)
    s = EMAIL.sub('<courriel>', s)
    s = SECRET.sub(r'\1***', s)
    s = BEARER.sub(r'\1***', s)
    s = LONGTOK.sub('<jeton>', s)
    return s[:n]

say(f'Recensement A15 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule)')
try:
    say('Code déployé :', open('.deployed_commit').read().strip()[:12])
except OSError:
    say('Code déployé : .deployed_commit absent')

# ── 1. Tâches programmées : planificateur et workers, 48 h ──────────────────────────────────────────────────────────
try:
    say('\n=== 1. Tâches programmées (journal des 48 dernières heures)')
    from Flask.celery_app import celery_app
    beat = celery_app.conf.beat_schedule
    LINE = re.compile(r'celery\[\d+\]: \[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+: (\w+)/[\w-]+\] (.*)$')
    SENT = re.compile(r'Scheduler: Sending due task (\S+) \(([^)]+)\)')
    DONE = re.compile(r'Task (\S+)\[[\w-]+\] succeeded in ([\d.]+)s: (.*)$')
    FAIL = re.compile(r'Task (\S+)\[[\w-]+\] raised unexpected: (.*)$')
    RETRY = re.compile(r'Task (\S+)\[[\w-]+\] retry: (.*)$')
    HARD = re.compile(r'Hard time limit \((\d+)s\) exceeded for (\S+?)\[')
    SOFT = re.compile(r'Soft time limit \((\d+)s\) exceeded for (\S+?)\[')
    LOST = re.compile(r'WorkerLostError|Worker exited prematurely')
    BADRET = re.compile(r"""['"](?:success|ok)['"]:\s*(?:False|false)|['"]status['"]:\s*['"](?:error|failed|failure)['"]|['"]error['"]:\s*['"][^'"]""")
    st = collections.defaultdict(lambda: {'sent': 0, 'ok': 0, 'bad_ret': 0, 'fail': 0, 'retry': 0, 'hard': 0, 'soft': 0,
                                          'dur': [], 'last_ok': None, 'last_ret': None, 'last_err': None, 'last_err_at': None})
    lost = 0
    def journal(extra):
        return subprocess.Popen(f"journalctl --since '-48h' --no-pager {extra} 2>/dev/null", shell=True, stdout=subprocess.PIPE,
                                text=True, errors='replace')
    n_lines = 0
    for extra in ('SYSLOG_IDENTIFIER=celery', ''):
        st.clear(); lost = 0; n_lines = 0               # deuxième lecture (journal entier) : on repart de zéro
        p = journal(extra)
        for raw in p.stdout:
            m = LINE.search(raw)
            if not m:
                continue
            n_lines += 1
            at, level, msg = m.groups()
            if (x := SENT.search(msg)):
                st[x.group(2)]['sent'] += 1
            elif (x := DONE.search(msg)):
                s = st[x.group(1)]; s['ok'] += 1; s['dur'].append(float(x.group(2))); s['last_ok'] = at; s['last_ret'] = x.group(3)
                if BADRET.search(x.group(3)):
                    s['bad_ret'] += 1
            elif (x := FAIL.search(msg)):
                s = st[x.group(1)]; s['fail'] += 1; s['last_err'] = x.group(2); s['last_err_at'] = at
            elif (x := RETRY.search(msg)):
                st[x.group(1)]['retry'] += 1
            elif (x := HARD.search(msg)):
                s = st[x.group(2)]; s['hard'] += 1; s['last_err'] = f'limite dure de {x.group(1)} s'; s['last_err_at'] = at
            elif (x := SOFT.search(msg)):
                st[x.group(2)]['soft'] += 1
            elif LOST.search(msg):
                lost += 1
        p.wait()
        if n_lines > 100:
            break
    say(f'Lignes de journal lues : {n_lines} ; processus de worker perdus (WorkerLostError) : {lost}')

    def periodic(sched):
        # crontab de Celery : minute heure jour-du-mois mois jour-de-la-semaine ; « rare » = un jour du mois, un mois ou un
        # seul jour de la semaine imposé (peut ne pas tomber dans les 48 h)
        m = re.match(r'<crontab: (\S+) (\S+) (\S+) (\S+) (\S+)', str(sched))
        if not m:
            return True
        dom, moy, dow = m.group(3), m.group(4), m.group(5)
        return dom == '*' and moy == '*' and (dow == '*' or re.search(r'[-,]', dow) is not None)
    classes = collections.defaultdict(list)
    for entry, conf in sorted(beat.items()):
        task = conf.get('task'); s = st.get(task, None) or st[task]
        sched = str(conf.get('schedule'))
        if s['ok'] == 0 and s['fail'] == 0 and s['hard'] == 0:
            cls = 'jamais exécutée en 48 h' + ('' if periodic(conf.get('schedule')) else ' (planning hebdomadaire ou plus rare)')
        elif s['ok'] == 0:
            cls = 'exécutée, jamais réussie'
        elif s['fail'] or s['hard']:
            cls = 'réussites et échecs'
        elif s['bad_ret']:
            cls = 'réussie, mais annonce un échec'
        else:
            cls = 'réussie'
        classes[cls].append((entry, task, sched, s))
    say('Entrées du planificateur :', len(beat), '|', ' ; '.join(f'{k} : {len(v)}' for k, v in sorted(classes.items())))
    for cls in sorted(classes):
        say(f'\n-- {cls} ({len(classes[cls])})')
        for entry, task, sched, s in classes[cls]:
            dur = f"durée médiane {sorted(s['dur'])[len(s['dur']) // 2]:.1f} s, max {max(s['dur']):.1f} s" if s['dur'] else 'durée —'
            say(f"  {entry} [{task}] {mask(sched, 80)}")
            say(f"     envois {s['sent']}, réussites {s['ok']} (dont annonçant un échec {s['bad_ret']}), échecs {s['fail']}, "
                f"limite dure {s['hard']}, limite souple {s['soft']}, reprises {s['retry']} ; {dur} ; dernière réussite {s['last_ok'] or '—'}")
            if cls != 'réussie' and s['last_ret'] is not None:
                say(f"     dernier retour : {mask(s['last_ret'], 220)}")
            if s['last_err']:
                say(f"     dernier échec ({s['last_err_at']}) : {mask(s['last_err'], 220)}")
    others = {t: s for t, s in st.items() if t not in {c.get('task') for c in beat.values()} and (s['ok'] or s['fail'] or s['hard'])}
    say(f'\n-- Tâches exécutées hors planning (à la demande) : {len(others)}')
    for t, s in sorted(others.items(), key=lambda kv: -(kv[1]['fail'] + kv[1]['hard'])):
        if s['fail'] or s['hard'] or s['bad_ret']:
            say(f"  {t} : réussites {s['ok']} (annonçant un échec {s['bad_ret']}), échecs {s['fail']}, limite dure {s['hard']} ; "
                f"dernier échec : {mask(s['last_err'] or '—', 160)}")

except Exception as e:
    say(f'*** Partie 1 en échec : {type(e).__name__} {mask(e, 200)} (les autres parties continuent)')

# ── 2. PostgreSQL : lignes et donnée la plus récente de chaque table ─────────────────────────────────────────────────
try:
    say('\n=== 2. PostgreSQL (lignes estimées ; donnée la plus récente)')
    import psycopg2
    pg = psycopg2.connect(os.environ['DATABASE_URL'])
    pg.set_session(readonly=True, autocommit=True)
    cur = pg.cursor()
    cur.execute("SET statement_timeout = '4s'")
    cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname = 'public' ORDER BY relname")
    tables = cur.fetchall()
    cur.execute("""SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'
                   AND data_type IN ('timestamp with time zone', 'timestamp without time zone', 'date')""")
    tcols = collections.defaultdict(list)
    for t, c in cur.fetchall():
        tcols[t].append(c)
    pg_flags = collections.Counter()
    for t, n in tables:
        cols = tcols.get(t, [])
        col = next((c for c in PREF if c in cols), cols[0] if cols else None)
        newest, age = '—', None
        if col:
            try:
                cur.execute(f'SELECT max("{col}") FROM "{t}"')
                v = cur.fetchone()[0]
                if v is not None:
                    if not hasattr(v, 'hour'):
                        v = datetime(v.year, v.month, v.day, tzinfo=timezone.utc)
                    elif v.tzinfo is None:
                        v = v.replace(tzinfo=timezone.utc)
                    age = (NOW - v).total_seconds() / 3600
                    newest = f'{v:%Y-%m-%d %H:%M}'
            except Exception as e:
                newest = 'délai dépassé' if 'timeout' in str(e).lower() else f'erreur {type(e).__name__}'
        flag = 'vide' if n == 0 else ('figée > 72 h' if age is not None and age > 72 else ('' if col else 'sans date'))
        pg_flags[flag or 'à jour'] += 1
        say(f"  {t:44s} {n:>11,} lignes ; {col or '—':14s} {newest:16s} {'' if age is None else f'{age:8.1f} h'} {flag}")
    say('Bilan PostgreSQL :', dict(pg_flags))

except Exception as e:
    say(f'*** Partie 2 en échec : {type(e).__name__} {mask(e, 200)} (les autres parties continuent)')

# ── 3. Redis : familles de clés, durée de vie, âge des valeurs datées ────────────────────────────────────────────────
try:
    say('\n=== 3. Redis (familles de clés ; âge des valeurs datées sur un échantillon de 5 par famille)')
    from Flask.utils.redis_cache import redis_conn
    r = redis_conn()
    def norm(seg):
        if '@' in seg: return '<courriel>'
        if re.fullmatch(r'[0-9a-fA-F-]{16,}', seg): return '<id>'
        if re.fullmatch(r'\d+', seg): return '#'
        return seg
    fam = collections.defaultdict(list)                 # 5 clés d'échantillon par famille
    counts = collections.Counter()
    total = 0
    for k in r.scan_iter(count=1000):
        k = k.decode('utf-8', 'replace') if isinstance(k, bytes) else k
        total += 1
        parts = k.split(':')
        f = ':'.join(norm(x) for x in parts[:2]) + (':…' if len(parts) > 2 else '')
        counts[f] += 1
        if len(fam[f]) < 5:
            fam[f].append(k)
    TSF = ('stored_at', 'updated_at', 'generated_at', 'computed_at', 'fetched_at', 'timestamp', 'as_of', 'last_update',
           'collected_at', 'scanned_at', 'created_at', 'ts', 'date')
    def age_of(v):
        try:
            d = json.loads(v)
        except Exception:
            return None
        if not isinstance(d, dict):
            return None
        for f in TSF:
            x = d.get(f)
            if isinstance(x, (int, float)) and x > 1e9:
                return (NOW.timestamp() - (x / 1000 if x > 1e12 else x)) / 3600
            if isinstance(x, str):
                try:
                    t = datetime.fromisoformat(x.replace('Z', '+00:00'))
                    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
                    return (NOW - t).total_seconds() / 3600
                except Exception:
                    continue
        return None
    info = r.info('memory')
    say(f"Clés : {total} ; mémoire {info.get('used_memory_human')} ; politique {info.get('maxmemory_policy')}")
    for f, n in counts.most_common():
        ks = fam.get(f, [])
        ttls, ages, types = [], [], collections.Counter()
        for k in ks:
            try:
                ty = r.type(k); ty = ty.decode() if isinstance(ty, bytes) else ty; types[ty] += 1
                ttls.append(r.ttl(k))
                if ty == 'string' and (r.strlen(k) or 0) < 5_000_000:
                    a = age_of(r.get(k))
                    if a is not None:
                        ages.append(a)
            except Exception:
                continue
        no_ttl = sum(1 for x in ttls if x == -1)
        say(f"  {mask(f, 60):60s} {n:>7} clés ; {'/'.join(types)} ; sans expiration {no_ttl}/{len(ttls)} ; "
            f"âge daté {'—' if not ages else f'{min(ages):.1f} à {max(ages):.1f} h'}")

except Exception as e:
    say(f'*** Partie 3 en échec : {type(e).__name__} {mask(e, 200)} (les autres parties continuent)')

# ── 4. SQLite ────────────────────────────────────────────────────────────────────────────────────────────────────────
try:
    say('\n=== 4. SQLite (lecture seule)')
    dirs = [p for p in (os.environ.get('GEOPOL_INSTANCE_DIR'), '/var/www/geopol/instance', '/var/www/geopol/Flask/instance') if p]
    seen = set()
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            p = os.path.realpath(os.path.join(d, fn))
            if not fn.endswith('.db') or p in seen:
                continue
            seen.add(p)
            try:
                db = sqlite3.connect(f'file:{p}?mode=ro', uri=True, timeout=5)
                steps = [0]
                def guard():
                    steps[0] += 1
                    return 1 if steps[0] > 2000 else 0
                say(f'  {p} ({os.path.getsize(p) / 1e6:.1f} Mo)')
                for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
                    cols = [c[1] for c in db.execute(f'PRAGMA table_info("{t}")')]
                    n = db.execute(f'SELECT max(rowid) FROM "{t}"').fetchone()[0] if 'WITHOUT' not in t else None
                    col = next((c for c in PREF if c in cols), None)
                    newest = '—'
                    if col:
                        steps[0] = 0
                        db.set_progress_handler(guard, 10000)
                        try:
                            newest = str(db.execute(f'SELECT max("{col}") FROM "{t}"').fetchone()[0])[:19]
                        except sqlite3.OperationalError:
                            newest = 'trop long'
                        db.set_progress_handler(None, 0)
                    say(f'     {t:40s} rowid max {n if n is not None else "—":>10} ; {col or "—":14s} {newest}')
                db.close()
            except Exception as e:
                say(f'  {p} : {type(e).__name__} {mask(e, 120)}')

except Exception as e:
    say(f'*** Partie 4 en échec : {type(e).__name__} {mask(e, 200)} (les autres parties continuent)')

# ── 5. Pages publiques (GET, comme un visiteur) ──────────────────────────────────────────────────────────────────────
try:
    say('\n=== 5. Pages (GET https://geopolanalytics.fr, sans session)')
    PAGES = """/ /about /academy/ /account /alerts/ /archiviste-v4/ /archiviste-v4/compare /archiviste-v4/health /archiviste/
    /auth/alerts/types /cartographie /cartographie/ /cartographie/health /config /core/health /dashboard /demo-dashboard
    /demo-stats /demographic/ /dev-cli/ /economic/ /economic/alerts /economic/cache /economic/commodities /economic/crypto
    /economic/france /economic/international /economic/markets /economic/quant /economic/strategic-metals
    /economic/strategic-metals/lithium /economic/structural /economic/tickers /economic/trade-alerts /economic/watchlist
    /flux-strategiques/ /flux-strategiques/alerts /flux-strategiques/compare /flux-strategiques/comparison
    /flux-strategiques/map /flux-strategiques/material /flux-strategiques/metrics /flux-strategiques/supply-risk /health
    /ia-analysis /investo-meter/ /map /map/ /methodology /omega/network /oracle/calibration /oracle/dashboard
    /oracle/epistemic /oracle/game-theory/overlay /oracle/history /oracle/outcomes /oracle/weights /osome /osome/
    /politico-meter/ /politico-meter/config /privacy /rapports /satellite /satellite/ /satellite/health /satellite/layers /sdr/
    /sdr/dashboard /sdr/global /sdr/global/stats /security-governance /security-governance/
    /security-governance/circuit-breakers /settings /settings/ /social /social/ /system/stats /thematic/health
    /thematic/trends /tradebot/ /tradebot/performances /weak-indicators /weak-indicators/""".split()
    ctx = ssl.create_default_context()
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ctx))
    pstat = collections.Counter()
    for path in PAGES:
        t0 = time.time()
        try:
            resp = opener.open(urllib.request.Request('https://geopolanalytics.fr' + path, headers={'User-Agent': 'geopol-recensement-A15'}), timeout=30)
            code, size = resp.status, len(resp.read())
        except urllib.error.HTTPError as e:
            code, size = e.code, 0
        except Exception as e:
            code, size = f'{type(e).__name__}', 0
        pstat[code] += 1
        say(f'  {path:44s} {code} {time.time() - t0:5.1f} s {size:>9} o')
        time.sleep(0.5)
    say('Bilan des pages :', dict(pstat))

except Exception as e:
    say(f'*** Partie 5 en échec : {type(e).__name__} {mask(e, 200)} (les autres parties continuent)')

open(OUT, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
# Résumé à l'écran
print(lines[0]); print(lines[1])
for ln in lines:
    if ln.startswith(('Lignes de journal', 'Entrées du planificateur', 'Bilan PostgreSQL', 'Clés :', 'Bilan des pages')):
        print(ln)
print(f'\nRapport complet : {OUT} ({len(lines)} lignes), à transmettre en pièce jointe.')
PY
```

### A16 — Mémoire par service et réglage de Redis (audit fonctionnel, 17/12/2026 ; avant le 21/12)

Lecture seule, quelques secondes. Voir `Flask/AUDIT_FONCTIONNEL_2026-12.md`, § 5 (B1.2 et B1.5).

```bash
# A16 — Mémoire par service et réglage de Redis (audit fonctionnel, 17/12/2026). LECTURE SEULE, quelques secondes.
# Répond à deux questions du relevé A15 : qui occupe la mémoire (dont les workers du Trade-Bot et le modèle de langue
# local) ; Redis peut-il effacer des clés (politique allkeys-lru relevée par A15) ?
echo "=== Mémoire de la machine"; free -m
echo; echo "=== Mémoire par service (RSS cumulée des processus de chaque unité, en Mo)"
for u in $(systemctl list-units --type=service --state=running --no-legend --plain | awk '{print $1}' | grep -Ei 'geopol|celery|gunicorn|llama|redis|postgres|nginx|grafana|prometheus'); do
  cg=$(systemctl show -p ControlGroup --value "$u")
  pids=$(cat /sys/fs/cgroup${cg}/cgroup.procs 2>/dev/null | tr '\n' ',' | sed 's/,$//')
  [ -z "$pids" ] && continue
  rss=$(ps -o rss= -p "$pids" 2>/dev/null | awk '{s+=$1} END {printf "%.0f", s/1024}')
  n=$(echo "$pids" | tr ',' '\n' | wc -l)
  swap=$(for p in $(echo "$pids" | tr ',' ' '); do awk '/VmSwap/ {print $2}' /proc/$p/status 2>/dev/null; done | awk '{s+=$1} END {printf "%.0f", s/1024}')
  printf "  %-40s %3s processus  RSS %6s Mo  swap %6s Mo\n" "$u" "$n" "$rss" "$swap"
done | sort -k5 -n -r
echo; echo "=== Les 15 processus les plus gros"
ps -eo pid,rss,etime,args --sort=-rss | head -16 | awk 'NR==1 {print; next} {printf "%7s %7.0f Mo %12s ", $1, $2/1024, $3; $1=$2=$3=""; print substr($0, 1, 110)}' \
  | sed -E 's/(--?(api-?key|token|password|secret)[ =])[^ ]+/\1***/Ig; s/((key|token|password|secret)=)[^ &]+/\1***/Ig; s/[[:alnum:]._%+-]+@[[:alnum:].-]+\.[[:alpha:]]+/<courriel>/g'
echo; echo "=== Redis : limite de mémoire et politique d'éviction"
(cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY2'
from Flask.utils.redis_cache import redis_conn
r = redis_conn()
for k in ('maxmemory', 'maxmemory-policy'):
    try:
        print(' ', k, ':', r.config_get(k).get(k))
    except Exception as e:
        print(' ', k, ': lecture impossible (', type(e).__name__, ')')
i = r.info()
print(' ', {k: i.get(k) for k in ('used_memory_human', 'used_memory_peak_human', 'maxmemory_human', 'evicted_keys', 'expired_keys')})
PY2
)
echo; echo "=== Arrêts du noyau pour manque de mémoire (7 derniers jours)"
journalctl -k --since '-7d' --no-pager 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process' | tail -15
```

### A17 — Contrôle des lots 1 et 2 de l'audit fonctionnel après déploiement (17/12/2026)

Lecture seule. Voir `Flask/AUDIT_FONCTIONNEL_2026-12.md`, § 6. Essayée en local sur des lignes de journal factices.

```bash
# A17 — Contrôle des lots 1 et 2 de l'audit fonctionnel après déploiement (17/12/2026). LECTURE SEULE, quelques
# secondes. À lancer quelques heures après le redémarrage des services : la collecte RSS passe toutes les 2 heures,
# la tâche INSEE à 19:00.
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import os, subprocess, urllib.request, urllib.error, json
import psycopg2

print('Code déployé :', open('.deployed_commit').read().strip()[:12] if os.path.exists('.deployed_commit') else '?')

print('\n=== File RAG PostgreSQL (attendu : aucun déclencheur, ni fonction, ni table)')
pg = psycopg2.connect(os.environ['DATABASE_URL']); pg.set_session(readonly=True, autocommit=True)
cur = pg.cursor()
cur.execute("SELECT tgname FROM pg_trigger WHERE tgname LIKE 'rag_trg_%'")
print('  déclencheurs rag_trg_* :', [r[0] for r in cur.fetchall()] or 'aucun')
cur.execute("SELECT count(*) FROM pg_proc WHERE proname = 'fn_rag_enqueue'")
print('  fonction fn_rag_enqueue :', 'présente' if cur.fetchone()[0] else 'absente')
cur.execute("SELECT to_regclass('rag_reindex_queue') IS NOT NULL")
print('  table rag_reindex_queue :', 'présente' if cur.fetchone()[0] else 'absente')
cur.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
print('  taille de la base :', cur.fetchone()[0])

print('\n=== Pages (attendu : 404, 404, 501, avec un message)')
for path in ('/economic/strategic-metals/lithium', '/sdr/global/stats', '/flux-strategiques/metrics'):
    try:
        r = urllib.request.urlopen('https://geopolanalytics.fr' + path, timeout=20); code, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read()
    text = body.decode('utf-8', 'replace')
    print(f'  {path:40s} {code} ; message : {"oui" if ("non disponible" in text) else "non"}')

print('\n=== Réglages vus par un visiteur (attendu : email = {"enabled": ...} seulement)')
r = urllib.request.urlopen('https://geopolanalytics.fr/api/settings', timeout=20)
email = json.loads(r.read()).get('email')
print('  section email :', sorted(email) if isinstance(email, dict) else email)

print('\n=== Collecte RSS depuis 24 h (attendu : « succeeded » avec complete, et plus de « Hard time limit »)')
out = subprocess.run("journalctl --since '-24h' --no-pager 2>/dev/null | grep -E 'fetch_rss_auto\\[.*(succeeded|raised)|"
                     "Hard time limit.*fetch_rss_auto|\\[RSS\\] [0-9]+ flux dus'", shell=True, capture_output=True,
                     text=True).stdout.strip().splitlines()
import re as _re
for line in out[-8:]:
    at = _re.search(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", line)
    at = at.group(1) if at else '?'
    if 'succeeded in' in line:
        d = _re.search(r"succeeded in ([\d.]+)s", line).group(1)
        k = _re.search(r"'feeds_due': (\d+), 'feeds_processed': (\d+), 'feeds_deferred': (\d+), 'complete': (\w+)", line)
        print(f"  {at} réussi en {float(d):.0f} s" + (f" ; dus {k.group(1)}, traités {k.group(2)}, reportés {k.group(3)}, complet {k.group(4)}" if k else ''))
    elif 'Hard time limit' in line:
        print(f"  {at} tué par la limite dure")
    elif 'raised unexpected' in line:
        print(f"  {at} échec : {line.split('raised unexpected:', 1)[1].strip()[:120]}")
    elif 'flux dus' in line:
        print(f"  {at} {line.split('[RSS]', 1)[1].strip()[:160]}")
if not out:
    print('  aucune ligne')

print('\n=== Tâche INSEE (journal depuis 18:55 ; attendu après 19:05 : succeeded … \'success\': True)')
out = subprocess.run("journalctl --since '18:55' --no-pager 2>/dev/null | grep -E 'update_insee_data\\[' | tail -3",
                     shell=True, capture_output=True, text=True).stdout.strip()
print(' ', out[-600:] if out else 'aucune ligne (avant 19:00, ou passage non encore fait)')
PY
```

### A18 — Journal du serveur, référence pour la suite hors serveur (17/12/2026 ; avant l'arrêt du 21/12)

Lecture du journal. Écrit deux fichiers dans `/var/www/geopol/data/references_202612/`, que la sauvegarde de configuration emporte la nuit suivante : les avertissements et erreurs masqués, et leur synthèse à transmettre. Essayée en local sur un faux journal (masquage, regroupement, filtrage). Voir `Flask/AUDIT_FONCTIONNEL_2026-12.md`, § 4.

```bash
# A18 — Journal du serveur : référence pour la suite hors serveur (audit fonctionnel, 17/12/2026). LECTURE du journal.
# Après l'arrêt du 21/12, le journal disparaît avec la machine : c'est la seule trace du comportement réel du système
# (erreurs, avertissements, limites de temps, sources en panne). Cette commande en garde les avertissements et les
# erreurs des services du site, masqués, dans deux fichiers :
#   /var/www/geopol/data/references_202612/journal_alertes_<date>.txt.gz  toutes les lignes retenues (sauvegardées hors
#       serveur la nuit suivante : le dossier /var/www/geopol/data fait partie de la sauvegarde de configuration, X1) ;
#   /var/www/geopol/data/references_202612/journal_synthese_<date>.txt    la synthèse par service et par type de message,
#       à transmettre en pièce jointe.
# Masqués : adresses électroniques, adresses IP, identifiants dans les URL, paramètres secrets, jetons longs.
# Rien d'autre n'est écrit. Durée : quelques minutes ; mémoire bornée (lecture en flux).
cd /var/www/geopol && .venv/bin/python3 - <<'PY'
import collections, gzip, os, re, subprocess, time
from datetime import datetime, timezone

NOW = datetime.now(timezone.utc)
DIR = '/var/www/geopol/data/references_202612'
os.makedirs(DIR, exist_ok=True)
FULL = f'{DIR}/journal_alertes_{NOW:%Y%m%d-%H%M}.txt.gz'
SUMMARY = f'{DIR}/journal_synthese_{NOW:%Y%m%d-%H%M}.txt'
SINCE = '-30d'

EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
SECRET = re.compile(r'(?i)((?:api[_-]?key|apikey|token|access_token|secret|password|passwd|pwd|key|auth|sig|signature)=)[^&\s\'"]+')
BEARER = re.compile(r'(?i)(bearer\s+)\S+')
CRED = re.compile(r'://[^/\s:@]+:[^/\s@]+@')
LONGTOK = re.compile(r'\b[A-Za-z0-9_\-]{32,}\b')
IPV4 = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}\b')
IPV6 = re.compile(r'\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b')
def mask(s):
    s = CRED.sub('://<identifiants>@', s)
    s = EMAIL.sub('<courriel>', s)
    s = SECRET.sub(r'\1***', s)
    s = BEARER.sub(r'\1***', s)
    s = LONGTOK.sub('<jeton>', s)
    s = IPV4.sub('<ip>', s)
    s = IPV6.sub('<ip>', s)
    return s

KEEP = re.compile(r'\b(WARNING|WARN|ERROR|CRITICAL|FATAL)\b|Traceback|raised unexpected|time limit|WorkerLostError|'
                  r'Killed|out of memory|Exception|exceeded', re.I)
LEVEL = re.compile(r'\b(CRITICAL|FATAL|ERROR|WARNING|WARN)\b')
PREFIX = re.compile(r'^\S+\s+\S+\s+[^:\[]+(?:\[\d+\])?:\s?')                     # date, machine, processus[pid]:
CELERY = re.compile(r'^\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+: (\w+)/[\w-]+\]\s*')
URL = re.compile(r'https?://([^/\s\'"]+)[^\s\'"]*')
UUIDISH = re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b[0-9a-f]{12,}\b', re.I)
NUM = re.compile(r'\d+(?:[.,]\d+)?')
QUOTED = re.compile(r"'[^']{25,}'|\"[^\"]{25,}\"")
def template(msg):
    t = URL.sub(lambda m: f'<url:{m.group(1)}>', msg)
    t = UUIDISH.sub('<id>', t)
    t = QUOTED.sub("'…'", t)
    t = NUM.sub('#', t)
    return re.sub(r'\s+', ' ', t).strip()[:160]

units = [u for u in subprocess.run("systemctl list-units --type=service --all --plain --no-legend",
                                   shell=True, capture_output=True, text=True).stdout.split()
         if u.endswith('.service') and re.search(r'geopol|llama|ds-agent', u)]
MAXKEYS = 200_000
stats = collections.Counter()
first, last, example = {}, {}, {}
per_day = collections.Counter()
per_unit = collections.Counter()
read = kept = 0
started = time.time()
with gzip.open(FULL, 'wt', encoding='utf-8') as out:
    for unit in sorted(set(units)):
        p = subprocess.Popen(f"journalctl -u {unit} --since '{SINCE}' --no-pager -o short-iso 2>/dev/null",
                             shell=True, stdout=subprocess.PIPE, text=True, errors='replace')
        for raw in p.stdout:
            read += 1
            if not KEEP.search(raw):
                continue
            line = mask(raw.rstrip('\n'))
            kept += 1
            out.write(f'{unit}\t{line}\n')
            day = line[:10]
            msg = PREFIX.sub('', line, count=1)
            m = CELERY.match(msg)
            level = m.group(1).upper() if m else None
            if m:
                msg = msg[m.end():]
            if not level:
                lv = LEVEL.search(msg)
                level = lv.group(1).upper() if lv else 'AUTRE'
            level = 'WARNING' if level == 'WARN' else level
            key = (unit, level, template(msg))
            if key not in stats and len(stats) >= MAXKEYS:
                key = (unit, level, '<autres messages, au-delà de la limite de la synthèse>')
            stats[key] += 1
            first.setdefault(key, line[:19])
            last[key] = line[:19]
            example.setdefault(key, msg[:300])
            per_day[(day, level)] += 1
            per_unit[(unit, level)] += 1
        p.wait()

lines = [f'Synthèse du journal A18, {NOW:%d/%m/%Y %H:%M} UTC (fenêtre : {SINCE.lstrip("-")} ; ce que le journal conserve)',
         f'Services : {", ".join(sorted(set(units)))}',
         f'Lignes lues : {read} ; retenues (avertissements, erreurs) : {kept} ; types de messages : {len(stats)} ; '
         f'{time.time() - started:.0f} s',
         f'Fichier complet (masqué) : {FULL}', '',
         '=== Par service et par niveau']
for (u, lv), n in sorted(per_unit.items(), key=lambda kv: (-kv[1])):
    lines.append(f'  {u:40s} {lv:9s} {n:>9}')
lines += ['', '=== Par jour (ERROR et CRITICAL ; WARNING)']
days = sorted({d for d, _ in per_day})
for d in days:
    lines.append(f'  {d}  erreurs {per_day[(d, "ERROR")] + per_day[(d, "CRITICAL")] + per_day[(d, "FATAL")]:>7}  '
                 f'avertissements {per_day[(d, "WARNING")]:>7}  autres {per_day[(d, "AUTRE")]:>6}')
lines += ['', '=== Les 400 types de messages les plus fréquents (service, niveau, nombre, premier, dernier)']
for key, n in stats.most_common(400):
    u, lv, tpl = key
    lines.append(f'  [{u} {lv} ×{n} ; {first[key]} → {last[key]}] {tpl}')
    if example[key] != tpl:
        lines.append(f'      ex. : {example[key][:240]}')
lines += ['', '=== Erreurs rares (ERROR ou CRITICAL, 3 fois au plus) : 150 premières']
rare = [(k, n) for k, n in stats.items() if k[1] in ('ERROR', 'CRITICAL', 'FATAL') and n <= 3]
for key, n in sorted(rare, key=lambda kv: last[kv[0]], reverse=True)[:150]:
    lines.append(f'  [{key[0]} ×{n} ; {last[key]}] {example[key][:240]}')
open(SUMMARY, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('\n'.join(lines[:4]))
print(f'\nSynthèse à transmettre : {SUMMARY} ({len(lines)} lignes)')
print(f'Fichier complet, sauvegardé hors serveur la nuit prochaine : {FULL} ({os.path.getsize(FULL) / 1e6:.1f} Mo)')
PY
```

### A19 — Santé de chaque flux et volumes quotidiens, référence pour la suite hors serveur (17/12/2026 ; avant l'arrêt du 21/12)

Lecture seule (session PostgreSQL en lecture seule). Écrit deux fichiers dans `/var/www/geopol/data/references_202612/`, que la sauvegarde de configuration emporte la nuit suivante : la liste des flux avec leur état de santé (adresses masquées), et la synthèse à transmettre. La langue des flux n'est pas relevée (valeur par défaut du schéma, règle 9). Les comptes des réseaux sociaux n'ont pas de table de santé : seuls leurs volumes par type de source sont relevés. Une requête qui échoue (délai de 180 s) est signalée dans la synthèse sans perdre le reste. Essayée en local sur une base d'essai (comptes, semaines, masquage d'une clé dans une adresse, échec simulé d'une requête). Voir `Flask/AUDIT_FONCTIONNEL_2026-12.md`, § 4.

```bash
# A19 — Santé de chaque source et volumes quotidiens : référence pour la suite hors serveur (audit fonctionnel,
# 17/12/2026). LECTURE SEULE (PostgreSQL en session en lecture seule). Écrit dans /var/www/geopol/data/references_202612/,
# dossier que la sauvegarde de configuration emporte la nuit suivante :
#   flux_<date>.csv.gz       chaque flux RSS de la liste, avec son état de santé (rss_feed_health) ;
#   volumes_<date>.txt       la synthèse à transmettre : état des flux, volumes quotidiens sur 60 jours (articles,
#                            couverture du sentiment et des thèmes, messages sociaux par type de source), articles par
#                            pays d'édition et par semaine.
# La langue des flux n'est pas relevée : la colonne vaut « fr » par défaut dans le schéma (règle 9 de REGLES_DU_PROJET.md).
# Les dates des articles et des messages sont en heure locale du serveur, sans fuseau (relevé A15, B1.4).
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import collections, csv, gzip, io, os, re
from datetime import datetime, timezone, timedelta
import psycopg2

NOW = datetime.now(timezone.utc)
DIR = '/var/www/geopol/data/references_202612'
os.makedirs(DIR, exist_ok=True)
FEEDS = f'{DIR}/flux_{NOW:%Y%m%d-%H%M}.csv.gz'
SUMMARY = f'{DIR}/volumes_{NOW:%Y%m%d-%H%M}.txt'
SECRET = re.compile(r'(?i)((?:api[_-]?key|apikey|token|access_token|secret|password|key|auth|sig)=)[^&\s]+')
CRED = re.compile(r'://[^/\s:@]+:[^/\s@]+@')
def mask_url(u):
    return SECRET.sub(r'\1***', CRED.sub('://<identifiants>@', u or ''))

pg = psycopg2.connect(os.environ['DATABASE_URL'])
pg.set_session(readonly=True, autocommit=True)
cur = pg.cursor()
cur.execute("SET statement_timeout = '180s'")
out = [f'Relevé A19 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule)', '']
def query(sql):
    # Une requête qui échoue (délai de 180 s dépassé, table absente) est signalée dans la synthèse, sans perdre le reste.
    try:
        cur.execute(sql)
        return cur.fetchall()
    except psycopg2.Error as e:
        out.append(f'  ÉCHEC de la requête : {str(e).splitlines()[0][:200]}')
        return []

# ── 1. Flux RSS et leur santé ────────────────────────────────────────────────────────────────────────────────────────
try:
    from Flask.rss_health import kind_of
except Exception:
    kind_of = lambda o: (o or '').split(':')[0] or None
cur.execute("SELECT to_regclass('rss_feed_health') IS NOT NULL")
has_health = cur.fetchone()[0]
cur.execute("""SELECT f.id, f.url, f.name, f.category, f.country, f.enabled, f.is_default, f.created_at
               FROM rss_feeds f ORDER BY f.id""")
feeds = cur.fetchall()
health = {}
if has_health:
    cur.execute("SELECT * FROM rss_feed_health")
    cols = [d[0] for d in cur.description]
    for row in cur.fetchall():
        d = dict(zip(cols, row))
        health[d['feed_url']] = d
hcols = ['status', 'consecutive_failures', 'first_failure_at', 'last_attempt_at', 'last_success_at', 'last_new_article_at',
         'last_error', 'last_http_status', 'next_retry_at', 'auto_disabled_at', 'disabled_reason', 'updated_at']
buf = io.StringIO()
w = csv.writer(buf)
w.writerow(['id', 'url', 'nom', 'categorie', 'pays', 'actif', 'par_defaut', 'cree_le'] + hcols)
def age_days(v):
    if v is None or v == '':
        return None
    try:
        t = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        return (NOW - t).total_seconds() / 86400
    except Exception:
        return None
by_status, by_kind, by_country = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter)
never_ok, stale_ok, silent = [], 0, 0
for fid, url, name, cat, country, enabled, is_default, created in feeds:
    h = health.get(url, {})
    w.writerow([fid, mask_url(url), name, cat, country, enabled, is_default, created] + [h.get(c) for c in hcols])
    if not enabled:
        by_status['inactif (liste)'] += 1
        continue
    st = h.get('status') or 'jamais interrogé'
    by_status[st] += 1
    k = kind_of(h.get('last_error')) if h.get('last_error') else None
    if st != 'ok' and k:
        by_kind[k] += 1
    ok_age = age_days(h.get('last_success_at'))
    if ok_age is None:
        never_ok.append(name or url)
    elif ok_age > 7:
        stale_ok += 1
    na = age_days(h.get('last_new_article_at'))
    if ok_age is not None and ok_age <= 2 and (na is None or na > 30):
        silent += 1
    c = country or 'non renseigné'
    by_country[c]['flux'] += 1
    if ok_age is not None and ok_age <= 2:
        by_country[c]['lus en 48 h'] += 1
with gzip.open(FEEDS, 'wt', encoding='utf-8') as f:
    f.write(buf.getvalue())
orphans = [u for u in health if u not in {r[1] for r in feeds}]
active = sum(1 for r in feeds if r[5])
out += ['=== 1. Flux RSS',
        f'Flux de la liste : {len(feeds)} ; actifs : {active} ; état de santé connu : {len(health)} '
        f'(dont {len(orphans)} pour des adresses absentes de la liste)',
        'Flux actifs par état : ' + ' ; '.join(f'{k} {v}' for k, v in by_status.most_common()),
        'Dernière erreur des flux actifs qui ne sont pas « ok », par nature : ' + ' ; '.join(f'{k} {v}' for k, v in by_kind.most_common()),
        f'Flux actifs jamais lus avec succès : {len(never_ok)} ; dernière lecture réussie il y a plus de 7 jours : {stale_ok} ; '
        f'lus en 48 h mais sans article neuf depuis 30 jours : {silent}',
        'Flux actifs par pays d\'édition (flux ; lus avec succès en 48 h) :']
for c, v in sorted(by_country.items(), key=lambda kv: -kv[1]['flux']):
    out.append(f'  {c:14s} {v["flux"]:>4} ; {v["lus en 48 h"]:>4}')
if never_ok:
    out.append('Jamais lus avec succès (60 premiers) : ' + ' | '.join(str(n)[:40] for n in never_ok[:60]))

# ── 2. Volumes quotidiens sur 60 jours ───────────────────────────────────────────────────────────────────────────────
out += ['', '=== 2. Articles par jour (60 jours ; date d\'entrée en base, heure locale du serveur)',
        '  jour         articles   avec sentiment   avec au moins un thème']
rows = query("""SELECT a.created_at::date AS d, count(*),
                      count(*) FILTER (WHERE a.sentiment_type IS NOT NULL),
                      count(*) FILTER (WHERE EXISTS (SELECT 1 FROM theme_analyses t WHERE t.article_id = a.id))
               FROM articles a WHERE a.created_at >= now() - interval '60 days' GROUP BY 1 ORDER BY 1""")
for d, n, s, th in rows:
    out.append(f'  {d}  {n:>9}  {s:>9} ({100 * s / n:5.1f} %)  {th:>9} ({100 * th / n:5.1f} %)')

out += ['', '=== 3. Articles par pays d\'édition du flux et par semaine (8 semaines)']
rows = query("""SELECT date_trunc('week', a.created_at)::date AS w, coalesce(nullif(f.country, ''), 'non renseigné') AS c, count(*)
               FROM articles a LEFT JOIN rss_feeds f ON f.url = a.feed_url
               WHERE a.created_at >= now() - interval '56 days' GROUP BY 1, 2""")
weeks = collections.defaultdict(dict)
for wk, c, n in rows:
    weeks[c][wk] = n
wks = sorted({wk for d in weeks.values() for wk in d})
out.append('  pays           ' + ' '.join(f'{str(x)[5:]:>7}' for x in wks))
for c, d in sorted(weeks.items(), key=lambda kv: -sum(kv[1].values())):
    out.append(f'  {c:14s} ' + ' '.join(f'{d.get(x, 0):>7}' for x in wks))

out += ['', '=== 4. Messages sociaux par jour et par type de source (60 jours)']
rows = query("""SELECT created_at::date, coalesce(source_type, 'non renseigné'), count(*) FROM social_posts
               WHERE created_at >= now() - interval '60 days' GROUP BY 1, 2""")
soc = collections.defaultdict(dict)
for d, st, n in rows:
    soc[d][st] = n
types = sorted({t for v in soc.values() for t in v})
out.append('  jour       ' + ' '.join(f'{t[:10]:>10}' for t in types))
for d in sorted(soc):
    out.append(f'  {d} ' + ' '.join(f'{soc[d].get(t, 0):>10}' for t in types))

open(SUMMARY, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('\n'.join(out[:8]))
print(f'\nSynthèse à transmettre : {SUMMARY} ({len(out)} lignes)')
print(f'Liste des flux avec leur santé (sauvegardée hors serveur la nuit prochaine) : {FEEDS}')
PY
```

### A20 — Workers Celery : créations de l'application, processus tués au démarrage, swap (17/12/2026 ; avant et après le lot 3)

Lecture seule. Journal des 7 derniers jours des six workers, définition des unités (valeurs d'environnement masquées), historique du swap si `sar` le tient, compteurs du noyau. Écrit la synthèse `workers_<date>.txt` dans `/var/www/geopol/data/references_202612/`. Mesure ce qu'A18 laisse en hypothèse (audit fonctionnel, § 7, B2.1 et B2.2) : durée réelle de chaque création de l'application, tâche qui la porte, rafales de processus tués à 4 s, lien avec le swap. À lancer avant le déploiement du lot 3, puis un jour après : le second passage dit si le délai de 30 s supprime les processus tués au démarrage. Essayée en local sur un faux journal et un faux `sar`. Depuis le 18/12, elle lit aussi les heures de déploiement dans `/var/backups/geopol-deploy` et compte tout par période entre deux déploiements, ou entre réglages du serveur comme C1, datée par son fichier (taux ramenés à 24 h) : le lot 4 ayant été déployé avant la mesure prévue du lot 3 seul, c'est ainsi qu'on sépare les deux.

```bash
# A20 — Les workers Celery : coût des créations de l'application, processus du pool tués au démarrage, limites dures,
# activité du swap (audit fonctionnel, § 7, B2.1 et B2.2 ; 17/12/2026). LECTURE SEULE : journal des 7 derniers jours des
# six workers, définition des unités systemd (valeurs d'environnement masquées), historique du swap s'il existe (sar),
# compteurs du noyau. Écrit un seul fichier, la synthèse à transmettre :
#   /var/www/geopol/data/references_202612/workers_<date>.txt
# (le dossier part avec la sauvegarde de configuration la nuit suivante). Durée : une à trois minutes.
cd /var/www/geopol && .venv/bin/python3 - <<'PY'
import collections, glob, os, re, statistics, subprocess, time
from datetime import datetime, timezone, timedelta

NOW = datetime.now(timezone.utc)
DIR = '/var/www/geopol/data/references_202612'
os.makedirs(DIR, exist_ok=True)
OUT = f'{DIR}/workers_{NOW:%Y%m%d-%H%M}.txt'
DAYS = 7
UNITS = ['geopol-worker', 'geopol-data-worker', 'geopol-slow-worker', 'geopol-llm-worker',
         'geopol-stream-worker', 'geopol-tradebot-worker']

PREFIX = re.compile(r'^(\S+)\s+\S+\s+[^:\[]+(?:\[\d+\])?:\s?(.*)$')            # date, machine, processus[pid]:
CELERY = re.compile(r'^\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+: (\w+)/([\w-]+)\]\s?(.*)$')
HARD = re.compile(r'Hard time limit \(([\d.]+)s\) exceeded for ([\w.]+)\[')
SOFT = re.compile(r'Soft time limit \(([\d.]+)s\) exceeded for ([\w.]+)\[')
DONE = re.compile(r'Task ([\w.]+)\[[^\]]+\] (succeeded|raised unexpected|retry)(?: in ([\d.]+)s)?')
KILL9 = re.compile(r"Process '(ForkPoolWorker-\d+)' pid:\d+ exited with 'signal 9")
SECRETISH = re.compile(r'(?i)(pass|secret|token|key|auth|cred)')
CRED = re.compile(r'://[^/\s:@]+:[^/\s@]+@')

def ts_of(s):
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None

def q(values, p):
    v = sorted(values)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None

def fmt_s(x):
    return '—' if x is None else (f'{x:.0f} s' if x < 600 else f'{x / 60:.1f} min')

out = [f'Relevé A20 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule ; journal des {DAYS} derniers jours ; heures du journal, '
       f'heure locale du serveur)', '']

# ── 1. Définition des unités ─────────────────────────────────────────────────────────────────────────────────────────
KEEP_KEYS = ('ExecStart', 'MemoryMax', 'MemoryHigh', 'CPUQuota', 'Nice', 'TimeoutStopSec', 'KillMode', 'Restart',
             'OnCalendar', 'Persistent', 'RandomizedDelaySec')
out.append('=== 1. Unités (lignes utiles ; valeurs d\'environnement masquées sauf CELERY_WORKER_TYPE)')
for unit in UNITS + ['geopol-workers-restart.service', 'geopol-workers-restart.timer']:
    r = subprocess.run(['systemctl', 'cat', unit], capture_output=True, text=True)
    if r.returncode != 0:
        out.append(f'  {unit} : absente ({r.stderr.strip()[:80]})')
        continue
    lines = []
    for ln in r.stdout.splitlines():
        ln = ln.strip()
        if ln.startswith('Environment='):
            parts = []
            for kv in ln[len('Environment='):].split():
                k, _, v = kv.strip('"').partition('=')
                parts.append(f'{k}={v}' if k == 'CELERY_WORKER_TYPE' else f'{k}=<masqué>')
            lines.append('Environment=' + ' '.join(parts))
        elif ln.startswith(KEEP_KEYS):
            k, _, v = ln.partition('=')
            v = CRED.sub('://<identifiants>@', v)
            v = re.sub(r'(?i)(--?[\w-]*(?:pass|secret|token|key)[\w-]*[= ])\S+', r'\1<masqué>', v)
            lines.append(f'{k}={v}')
    out.append(f'  {unit} :')
    out += [f'    {x[:300]}' for x in lines] or ['    (aucune ligne retenue)']

# ── 2. Journal des workers ───────────────────────────────────────────────────────────────────────────────────────────
started = time.time()
U = {}
for unit in UNITS:
    st = dict(lines=0, ev=[], creations=[], open={}, unfinished=0, carry={}, carried=[], runtimes=collections.defaultdict(list),
              up=[], hard=collections.Counter(), hard_by_hour=collections.Counter(), soft=collections.Counter(),
              kill9=0, sigterm=0, created_main=0, killed_in_creation=collections.Counter(), per_day=collections.defaultdict(collections.Counter),
              by_hour=collections.defaultdict(collections.Counter))
    last_proc = None
    last_hard = (None, None)                     # (heure, tâche) de la dernière limite dure annoncée
    p = subprocess.Popen(['journalctl', '-u', unit, '--since', f'-{DAYS}d', '--no-pager', '-o', 'short-iso-precise'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for raw in p.stdout:
        st['lines'] += 1
        m = PREFIX.match(raw.rstrip('\n'))
        if not m:
            continue
        t = ts_of(m.group(1))
        if t is None:
            continue
        msg = m.group(2)
        c = CELERY.match(msg)
        if c:
            proc, msg = c.group(2), c.group(3)
            last_proc = proc
        else:
            proc = last_proc            # suite d'un message sur plusieurs lignes : même processus
        day, hour = t.strftime('%m-%d'), t.hour
        if 'GEOPOL ANALYTICS - System Initialization' in msg:
            if proc == 'MainProcess':
                st['created_main'] += 1
            else:
                if (unit, proc) in st['open']:
                    st['unfinished'] += 1
                st['open'][(unit, proc)] = t
                st['carry'][proc] = None         # la tâche en cours porte la création (durée connue à la fin)
            st['per_day'][day]['créations'] += 1
            st['by_hour'][hour]['créations'] += 1
        elif 'Application créée (profil=' in msg:
            t0 = st['open'].pop((unit, proc), None)
            if t0 is not None:
                d = (t - t0).total_seconds()
                st['creations'].append(d)
                st['ev'].append((t, 'création', d, None))
                st['carry'][proc] = d
        elif 'Timed out waiting for UP message' in msg:
            st['up'].append(t)
            st['ev'].append((t, 'tué au démarrage', None, None))
            st['per_day'][day]['tués au démarrage'] += 1
            st['by_hour'][hour]['tués au démarrage'] += 1
        elif KILL9.search(msg):
            st['kill9'] += 1
            victim = KILL9.search(msg).group(1)
            recent = last_hard[0] is not None and (t - last_hard[0]).total_seconds() <= 10
            task = last_hard[1] if recent else '(arrêt sans limite dure annoncée)'
            if (unit, victim) in st['open']:      # tué avant la fin de la création
                st['open'].pop((unit, victim))
                st['killed_in_creation'][task] += 1
                st['ev'].append((t, 'tuée pendant la création', None, task))
            if victim in st['carry']:
                st['carried'].append((task, None, st['carry'].pop(victim), 'tuée'))
        elif 'signal 15 (SIGTERM)' in msg and 'WorkerLostError' in msg:
            st['sigterm'] += 1
        else:
            h = HARD.search(msg)
            if h:
                st['hard'][h.group(2)] += 1
                st['per_day'][day]['limites dures'] += 1
                st['by_hour'][hour]['limites dures'] += 1
                last_hard = (t, h.group(2))
                st['ev'].append((t, 'limite dure', None, h.group(2)))
                continue
            s = SOFT.search(msg)
            if s:
                st['soft'][s.group(2)] += 1
                continue
            dn = DONE.search(msg)
            if dn:
                rt = float(dn.group(3)) if dn.group(3) else None
                if rt is not None:
                    st['runtimes'][dn.group(1)].append(rt)
                    if dn.group(2) == 'succeeded':
                        st['ev'].append((t, 'réussite', rt, dn.group(1)))
                if proc in st['carry']:
                    st['carried'].append((dn.group(1), rt, st['carry'].pop(proc), dn.group(2)))
    p.wait()
    st['unfinished'] += len(st['open'])
    U[unit] = st

out += ['', f'=== 2. Créations de l\'application par processus (bannière → « Application créée ») ; lecture en '
        f'{time.time() - started:.0f} s']
out.append('  service                   lignes   créations  médiane      p90      max  tuées pendant  sans fin  MainProcess  '
           'SIGKILL  SIGTERM')
for unit, st in U.items():
    cr = st['creations']
    killed = sum(st['killed_in_creation'].values())
    out.append(f'  {unit:24s} {st["lines"]:>8} {len(cr) + st["unfinished"] + killed:>10} '
               f'{fmt_s(statistics.median(cr) if cr else None):>8} {fmt_s(q(cr, 0.9)):>8} {fmt_s(max(cr) if cr else None):>8} '
               f'{killed:>14} {st["unfinished"]:>9} {st["created_main"]:>12} {st["kill9"]:>8} {st["sigterm"]:>8}')
out.append('  Durées : de la bannière à « Application créée », dans le même processus. « tuées pendant » : processus arrêté '
           'avant la fin de la création ; « sans fin » : bannière sans fin retrouvée (message absent du journal, ou '
           'processus arrêté sans trace). SIGKILL : processus du pool tués ; SIGTERM : tâches perdues au redémarrage.')

out += ['', '=== 3. La tâche qui porte la création : sa durée, rapportée à la médiane des autres passages de la même tâche']
for unit, st in U.items():
    if not st['carried']:
        continue
    out.append(f'  {unit} : {len(st["carried"])} tâches ont porté une création')
    by_task = collections.defaultdict(list)
    for task, rt, d, how in st['carried']:
        by_task[task].append((rt, d, how))
    rows = []
    for task, v in by_task.items():
        rts = [x[0] for x in v if x[0] is not None]
        killed = sum(1 for x in v if x[2] == 'tuée')
        inits = [x[1] for x in v if x[1] is not None]
        others = st['runtimes'].get(task, [])
        rows.append((len(v), task, statistics.median(rts) if rts else None, killed,
                     statistics.median(inits) if inits else None, statistics.median(others) if others else None,
                     len(others)))
    for n, task, med_c, killed, med_init, med_all, n_all in sorted(rows, reverse=True)[:12]:
        out.append(f'    {task[-55:]:55s} ×{n:<4} durée médiane {fmt_s(med_c):>8} ; tuées {killed:>3} ; création '
                   f'{fmt_s(med_init):>8} ; médiane de tous les passages {fmt_s(med_all):>8} ({n_all})')

out.append('  Tuées avant la fin de la création (la tâche annoncée à la limite dure juste avant l\'arrêt du processus) :')
for unit, st in U.items():
    for task, n in st['killed_in_creation'].most_common(8):
        out.append(f'    {unit:24s} {task[-60:]:60s} ×{n}')

# ── Périodes entre déploiements (dossiers de sauvegarde du script de déploiement : AAAAMMJJ-HHMMSS, heure locale) ──
deploys = []
for name in sorted(os.listdir('/var/backups/geopol-deploy')) if os.path.isdir('/var/backups/geopol-deploy') else []:
    try:
        deploys.append(datetime.strptime(name[:15], '%Y%m%d-%H%M%S').astimezone())
    except ValueError:
        pass
# Réglages du serveur hors déploiement : C1 (geopol-worker à un seul processus), daté par son fichier de réglage
labels = {d: 'déploiement' for d in deploys}
for f, lab in (('/etc/systemd/system/geopol-worker.service.d/zz-concurrence-audit.conf', 'C1'),):
    if os.path.exists(f):
        d = datetime.fromtimestamp(os.path.getmtime(f)).astimezone()
        deploys.append(d)
        labels[d] = lab
deploys.sort()
t_all = [e[0] for st in U.values() for e in st['ev']]
if t_all:
    start, stop = min(t_all).astimezone(), max(t_all).astimezone() + timedelta(seconds=1)
    cuts = [start] + [d for d in deploys if start < d < stop] + [stop]
    out += ['', '=== 3 bis. Par période entre deux déploiements ou réglages (dossiers de /var/backups/geopol-deploy, fichier de C1 ; taux ramenés à 24 h)']
    out.append('  Coupures dans la fenêtre : ' + (', '.join(f'{d:%d/%m %H:%M} ({labels.get(d, "?")})' for d in cuts[1:-1]) or 'aucune'))
    for a, b in zip(cuts, cuts[1:]):
        hours = (b - a).total_seconds() / 3600
        if hours <= 0:
            continue
        out.append(f'  du {a:%d/%m %H:%M} au {b:%d/%m %H:%M} ({hours:.1f} h) :')
        for unit, st in U.items():
            ev = [e for e in st['ev'] if a <= e[0] < b]
            if not ev:
                continue
            n = collections.Counter(e[1] for e in ev)
            cr = [e[2] for e in ev if e[1] == 'création']
            om_ok = sum(1 for e in ev if e[1] == 'réussite' and e[3].endswith('.omega_sweep'))
            om_kill = sum(1 for e in ev if e[1] == 'limite dure' and e[3].endswith('.omega_sweep'))
            r = lambda k: n[k] * 24 / hours
            line = (f'    {unit:24s} par 24 h : limites dures {r("limite dure"):6.0f} ; tués au démarrage {r("tué au démarrage"):6.0f} ; '
                    f'créations {(len(cr) + n["tuée pendant la création"]) * 24 / hours:5.0f} (médiane '
                    f'{fmt_s(statistics.median(cr) if cr else None)}, tuées pendant {r("tuée pendant la création"):4.0f})')
            if om_ok or om_kill:
                line += f' ; OMEGA réussis {om_ok * 24 / hours:4.0f}, tués {om_kill * 24 / hours:4.0f}'
            out.append(line)

out += ['', '=== 4. Par jour']
for unit, st in U.items():
    if not st['per_day']:
        continue
    out.append(f'  {unit}')
    for day in sorted(st['per_day']):
        c = st['per_day'][day]
        out.append(f'    {day}  créations {c["créations"]:>5}   tués au démarrage {c["tués au démarrage"]:>5}   '
                   f'limites dures {c["limites dures"]:>4}')

out += ['', '=== 5. Processus tués au démarrage (« Timed out waiting for UP message »), en rafales']
for unit, st in U.items():
    up = sorted(st['up'])
    if not up:
        continue
    bursts, cur = [], [up[0]]
    for a, b in zip(up, up[1:]):
        if (b - a).total_seconds() <= 60:
            cur.append(b)
        else:
            bursts.append(cur)
            cur = [b]
    bursts.append(cur)
    longest = max(bursts, key=len)
    out.append(f'  {unit} : {len(up)} en {DAYS} j ; {len(bursts)} rafales (écart ≤ 60 s) ; la plus longue : {len(longest)} '
               f'de suite, du {longest[0]:%m-%d %H:%M:%S} au {longest[-1]:%H:%M:%S}')

out += ['', '=== 5 bis. Profil horaire sur 7 jours (heure locale du journal, de 0 à 23 h)']
for unit, st in U.items():
    for what in ('créations', 'tués au démarrage', 'limites dures'):
        row = [st['by_hour'][h][what] for h in range(24)]
        if sum(row):
            out.append(f'  {unit:24s} {what:18s} ' + ' '.join(f'{x:>4}' for x in row))

out += ['', '=== 6. Limites dures par tâche (7 jours)']
for unit, st in U.items():
    for task, n in st['hard'].most_common(8):
        med = statistics.median(st['runtimes'][task]) if st['runtimes'].get(task) else None
        out.append(f'  {unit:24s} {task[-60:]:60s} ×{n:<5} médiane des réussites {fmt_s(med)}')

# ── 3. Swap ──────────────────────────────────────────────────────────────────────────────────────────────────────────
out += ['', '=== 7. Swap']
def vm():
    d = {}
    for ln in open('/proc/vmstat'):
        k, v = ln.split()
        d[k] = int(v)
    return d
a = vm(); time.sleep(30); b = vm()
out.append(f'  Maintenant (30 s) : {(b["pswpin"] - a["pswpin"]) / 30:.1f} pages lues du swap par seconde, '
           f'{(b["pswpout"] - a["pswpout"]) / 30:.1f} écrites')
mi = {ln.split(':')[0]: int(ln.split()[1]) for ln in open('/proc/meminfo') if ln.split()[0].rstrip(':') in
      ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree')}
out.append(f'  Mémoire disponible {mi["MemAvailable"] // 1024} Mo sur {mi["MemTotal"] // 1024} ; swap occupé '
           f'{(mi["SwapTotal"] - mi["SwapFree"]) // 1024} Mo sur {mi["SwapTotal"] // 1024}')
sar = subprocess.run(['bash', '-c', 'command -v sar'], capture_output=True, text=True).stdout.strip()
files = sorted(glob.glob('/var/log/sysstat/sa[0-9][0-9]') + glob.glob('/var/log/sa/sa[0-9][0-9]'), key=os.path.getmtime)
recent = [f for f in files if os.path.getmtime(f) >= time.time() - (DAYS + 1) * 86400]
if not sar or not recent:
    out.append(f'  Historique : sar {"présent" if sar else "absent"}, {len(recent)} fichier(s) récent(s) : pas '
               f'd\'historique du swap heure par heure.')
else:
    swap_h = {}                                   # (date, heure) → pages lues par seconde, moyenne
    for f in recent:
        r = subprocess.run([sar, '-W', '-f', f], capture_output=True, text=True, env={**os.environ, 'LC_ALL': 'C'})
        date = None
        acc = collections.defaultdict(list)
        for ln in r.stdout.splitlines():
            mdate = re.search(r'(\d\d)/(\d\d)/(\d{2,4})', ln) if date is None else None
            if mdate:
                date = f'{mdate.group(1)}-{mdate.group(2)}'
            mm = re.match(r'^(\d\d):\d\d:\d\d\s+([\d.]+)\s+([\d.]+)\s*$', ln)
            if mm and date:
                acc[int(mm.group(1))].append(float(mm.group(2)))
        for h, v in acc.items():
            swap_h[(date, h)] = sum(v) / len(v)
    up_h = collections.Counter()
    for t in U['geopol-worker']['up']:
        up_h[(t.strftime('%m-%d'), t.hour)] += 1
    keys = sorted(set(swap_h) | set(up_h))
    out.append(f'  Historique sar : {len(swap_h)} heures relevées. Les 15 heures où geopol-worker perd le plus de processus '
               f'au démarrage, avec les pages lues du swap par seconde (moyenne de l\'heure) :')
    for k in sorted(up_h, key=lambda k: -up_h[k])[:15]:
        out.append(f'    {k[0]} {k[1]:02d} h : {up_h[k]:>4} tués ; swap lu {swap_h.get(k, float("nan")):8.1f} p/s')
    pairs = [(swap_h[k], up_h.get(k, 0)) for k in keys if k in swap_h]
    if len(pairs) >= 24:
        xs, ys = zip(*pairs)
        try:
            out.append(f'  Corrélation (heure par heure, {len(pairs)} heures) entre le swap lu et les processus tués : '
                       f'{statistics.correlation(xs, ys):.2f}')
        except statistics.StatisticsError:
            out.append('  Corrélation non calculable (série constante).')
    quiet = [v for k, v in swap_h.items() if up_h.get(k, 0) == 0]
    busy = [v for k, v in swap_h.items() if up_h.get(k, 0) >= 10]
    out.append(f'  Swap lu, médiane des heures sans processus tué : {statistics.median(quiet) if quiet else float("nan"):.1f} p/s '
               f'({len(quiet)} h) ; des heures à 10 tués ou plus : {statistics.median(busy) if busy else float("nan"):.1f} p/s '
               f'({len(busy)} h)')

open(OUT, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('\n'.join(out[-40:]))
print(f'\nSynthèse à transmettre : {OUT} ({len(out)} lignes)')
PY
```

### A21 — Tailles et origine du sentiment, référence pour une remise en service (18/12/2026 ; avant l'arrêt du 21/12)

Lecture seule. Elle relève :
- **PostgreSQL** : les 40 plus grosses tables (données, index, TOAST), les index jamais lus, les lignes mortes ;
- **sentiment des articles** : origine par modèle d'analyse (`deferred` = enregistré sans analyse), pour toute la table et semaine par semaine, et la même lecture pour les messages sociaux ;
- **SQLite** : chaque base sous `/var/www/geopol`, avec ses tables les plus remplies ;
- **Redis** : clés par préfixe ;
- **disque** : dossiers du site, PostgreSQL, Redis, journaux.

Elle écrit `tailles_<date>.txt` dans `/var/www/geopol/data/references_202612/`. Le relevé A19 (audit fonctionnel, § 8) montre « 100 % des articles avec sentiment », un chiffre vide de sens puisque le code écrit toujours un type : la part réellement analysée se lit ici. Commande essayée en local sur une base d'essai, des bases SQLite et un Redis local.

```bash
# A21 — Tailles (PostgreSQL, SQLite, Redis, disque) et origine du sentiment des articles : référence pour une remise en
# service (audit fonctionnel, 18/12/2026). LECTURE SEULE (session PostgreSQL en lecture seule, SQLite ouvert en lecture
# seule, Redis lu par SCAN). Écrit un seul fichier, la synthèse à transmettre :
#   /var/www/geopol/data/references_202612/tailles_<date>.txt
# (le dossier part avec la sauvegarde de configuration la nuit suivante). Durée : quelques minutes (du, comptes SQLite).
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import collections, os, sqlite3, subprocess
from datetime import datetime, timezone
import psycopg2

NOW = datetime.now(timezone.utc)
ROOT = '/var/www/geopol'
DIR = '/var/www/geopol/data/references_202612'
os.makedirs(DIR, exist_ok=True)
OUT = f'{DIR}/tailles_{NOW:%Y%m%d-%H%M}.txt'
out = [f'Relevé A21 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule)', '']

def mo(b):
    if b is None:
        return '—'
    return (f'{b / 1e6:,.1f} Mo' if b < 10e6 else f'{b / 1e6:,.0f} Mo').replace(',', ' ')

pg = psycopg2.connect(os.environ['DATABASE_URL'])
pg.set_session(readonly=True, autocommit=True)
cur = pg.cursor()
cur.execute("SET statement_timeout = '300s'")
def query(sql):
    try:
        cur.execute(sql)
        return cur.fetchall()
    except psycopg2.Error as e:
        out.append(f'  ÉCHEC de la requête : {str(e).splitlines()[0][:200]}')
        return []

# ── 1. PostgreSQL ────────────────────────────────────────────────────────────────────────────────────────────────────
out.append('=== 1. PostgreSQL')
for name, size in query("SELECT current_database(), pg_database_size(current_database())"):
    out.append(f'  Base {name} : {mo(size)}')
rows = query("""SELECT c.relname, c.reltuples::bigint, pg_total_relation_size(c.oid), pg_relation_size(c.oid),
                       pg_indexes_size(c.oid), COALESCE(pg_total_relation_size(NULLIF(c.reltoastrelid, 0)), 0)
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                ORDER BY 3 DESC""")
out.append(f'  {len(rows)} tables. Les 40 plus grosses (lignes estimées ; total = données + index + TOAST) :')
out.append('    table                                     lignes      total     données      index       TOAST')
for t, n, tot, data, idx, toast in rows[:40]:
    out.append(f'    {t[:40]:40s} {n if n >= 0 else "?":>10} {mo(tot):>10} {mo(data):>10} {mo(idx):>10} {mo(toast):>10}')
reset = query("SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()")
out.append(f'  Index jamais lus depuis la remise à zéro des statistiques ({reset[0][0] if reset and reset[0][0] else "jamais remises à zéro"}),'
           f' hors index d\'unicité ; les 25 plus gros :')
for t, i, size in query("""SELECT s.relname, s.indexrelname, pg_relation_size(s.indexrelid)
                           FROM pg_stat_user_indexes s JOIN pg_index x ON x.indexrelid = s.indexrelid
                           WHERE s.idx_scan = 0 AND NOT x.indisunique AND NOT x.indisprimary
                           ORDER BY 3 DESC LIMIT 25"""):
    out.append(f'    {t[:30]:30s} {i[:45]:45s} {mo(size):>10}')
out.append('  Lignes mortes (les 15 tables qui en ont le plus) :')
for t, live, dead, av, aa in query("""SELECT relname, n_live_tup, n_dead_tup, last_autovacuum, last_autoanalyze
                                     FROM pg_stat_user_tables ORDER BY n_dead_tup DESC LIMIT 15"""):
    out.append(f'    {t[:40]:40s} vivantes {live:>10} mortes {dead:>10} ; dernier autovacuum {av:%Y-%m-%d %H:%M}' if av else
               f'    {t[:40]:40s} vivantes {live:>10} mortes {dead:>10} ; aucun autovacuum relevé')

# ── 2. Origine du sentiment ──────────────────────────────────────────────────────────────────────────────────────────
out += ['', '=== 2. Origine du sentiment des articles (analysis_model ; « deferred » = enregistré sans analyse)']
out.append('  Toute la table :')
for m, n, s0, first, last in query("""SELECT COALESCE(analysis_model, '(vide)'), count(*), count(*) FILTER (WHERE sentiment_score = 0),
                                             min(created_at)::date, max(created_at)::date
                                      FROM articles GROUP BY 1 ORDER BY 2 DESC"""):
    out.append(f'    {m[:28]:28s} {n:>9} articles ; score 0 : {s0:>8} ; du {first} au {last}')
rows = query("""SELECT date_trunc('week', created_at)::date, COALESCE(analysis_model, '(vide)'), count(*)
                FROM articles WHERE created_at >= now() - interval '63 days' GROUP BY 1, 2""")
weeks = collections.defaultdict(collections.Counter)
for w, m, n in rows:
    weeks[w][m] += n
models = [m for m, _ in sum(weeks.values(), collections.Counter()).most_common(6)]
out.append('  Par semaine (9 semaines ; semaines en cours ou de début de fenêtre incomplètes) :')
out.append('    semaine    ' + ' '.join(f'{m[:14]:>14}' for m in models) + '   part « deferred »')
for w in sorted(weeks):
    tot = sum(weeks[w].values())
    out.append(f'    {w}  ' + ' '.join(f'{weeks[w][m]:>14}' for m in models) +
               f'   {100 * weeks[w]["deferred"] / tot:5.1f} %')
out.append('  Messages sociaux (60 jours) : par type de source, sentiment absent, score 0, confiance absente ou nulle :')
for st, n, none, s0, c0 in query("""SELECT COALESCE(source_type, '(vide)'), count(*), count(*) FILTER (WHERE sentiment_type IS NULL),
                                           count(*) FILTER (WHERE sentiment_score = 0),
                                           count(*) FILTER (WHERE sentiment_confidence IS NULL OR sentiment_confidence = 0)
                                    FROM social_posts WHERE created_at >= now() - interval '60 days' GROUP BY 1 ORDER BY 2 DESC"""):
    out.append(f'    {st[:14]:14s} {n:>8} ; sans sentiment {none:>7} ; score 0 {s0:>7} ; confiance absente ou nulle {c0:>7}')

# ── 3. SQLite ────────────────────────────────────────────────────────────────────────────────────────────────────────
out += ['', '=== 3. Bases SQLite sous /var/www/geopol (hors .venv, node_modules, .git)']
files = []
for d, subdirs, names in os.walk(ROOT):
    subdirs[:] = [s for s in subdirs if s not in ('.venv', 'venv', 'node_modules', '.git', '__pycache__')]
    for f in names:
        if f.endswith(('.db', '.sqlite', '.sqlite3')):
            p = os.path.join(d, f)
            try:
                files.append((os.path.getsize(p), p))
            except OSError:
                pass
for size, p in sorted(files, reverse=True):
    mtime = datetime.fromtimestamp(os.path.getmtime(p), timezone.utc)
    out.append(f'  {p.replace(ROOT + "/", "")} : {mo(size)}, modifiée le {mtime:%Y-%m-%d %H:%M} UTC')
    if size == 0:
        continue
    try:
        con = sqlite3.connect(f'file:{p}?mode=ro', uri=True, timeout=5)
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        counts = []
        for t in tables:
            try:
                counts.append((con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0], t))
            except sqlite3.Error as e:
                counts.append((-1, f'{t} (illisible : {e})'))
        con.close()
        big = [f'{t} {n}' for n, t in sorted(counts, reverse=True) if n != 0][:12]
        empty = sum(1 for n, _ in counts if n == 0)
        out.append(f'    {len(tables)} tables, dont {empty} vides ; les plus remplies : ' + (', '.join(big) or '—'))
    except sqlite3.Error as e:
        out.append(f'    illisible : {e}')

# ── 4. Redis ─────────────────────────────────────────────────────────────────────────────────────────────────────────
out += ['', '=== 4. Redis (base 0)']
def rc(*args):
    return subprocess.run(['redis-cli', *args], capture_output=True, text=True, timeout=120).stdout
mem = dict(l.split(':', 1) for l in rc('INFO', 'memory').splitlines() if ':' in l)
if not mem:
    out.append('  Redis injoignable par redis-cli (ou authentification requise) : section non relevée.')
out.append(f'  Mémoire utilisée {mem.get("used_memory_human", "?").strip()} ; pic {mem.get("used_memory_peak_human", "?").strip()} ; '
           f'maxmemory {mem.get("maxmemory_human", "?").strip()} ({mem.get("maxmemory_policy", "?").strip()})')
prefixes = collections.Counter()
for k in rc('--scan').splitlines():                 # « --count » n'existe pas dans toutes les versions
    prefixes[':'.join(k.split(':')[:2]) if ':' in k else k.split('_')[0]] += 1
out.append(f'  {sum(prefixes.values())} clés ; les 30 préfixes les plus nombreux :')
for p, n in prefixes.most_common(30):
    out.append(f'    {p[:50]:50s} {n:>7}')

# ── 5. Disque ────────────────────────────────────────────────────────────────────────────────────────────────────────
out += ['', '=== 5. Disque']
out += ['  ' + l for l in subprocess.run(['df', '-h', '/'], capture_output=True, text=True).stdout.splitlines()]
du = subprocess.run(['du', '-x', '-d', '2', '-b', ROOT], capture_output=True, text=True, timeout=900).stdout.splitlines()
sizes = sorted(((int(l.split('\t')[0]), l.split('\t')[1]) for l in du if '\t' in l), reverse=True)
out.append(f'  {ROOT}, sur deux niveaux (les 25 plus gros) :')
for b, p in sizes[:25]:
    out.append(f'    {mo(b):>10}  {p.replace(ROOT, ".")}')
for p in ('/var/lib/postgresql', '/var/lib/redis', '/var/log', '/var/cache', '/root/.cache', '/home'):
    r = subprocess.run(['du', '-x', '-s', '-b', p], capture_output=True, text=True, timeout=600).stdout.split('\t')
    out.append(f'  {p:22s} {mo(int(r[0])) if r and r[0].isdigit() else "—":>10}')
try:
    out.append('  Journal systemd : ' + subprocess.run(['journalctl', '--disk-usage'], capture_output=True, text=True).stdout.strip())
except OSError as e:
    out.append(f'  Journal systemd : non relevé ({e})')

open(OUT, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('\n'.join(out[:12]))
print(f'\nSynthèse à transmettre : {OUT} ({len(out)} lignes)')
PY
```

### A22 — Pression mémoire de chaque worker, dans son groupe de contrôle (18/12/2026 ; avant le déploiement du lot 3)

Lecture seule : fichiers du noyau sous `/sys/fs/cgroup`, `systemctl show`, journal du noyau. Pour chaque service :
- mémoire actuelle et pic, plafonds `MemoryHigh` et `MemoryMax`, swap ;
- nombre de freinages au-delà de `MemoryHigh`, de contacts avec `MemoryMax`, d'arrêts par le noyau ;
- défauts de page majeurs ;
- part du temps passé bloqué sur la mémoire (PSI).

Elle écrit `cgroups_<date>.txt` dans `/var/www/geopol/data/references_202612/`. Elle tranche B2.7 de l'audit fonctionnel : A20 montre que la création de l'application est dix fois plus lente dans `geopol-worker` (plafonné à 1 500 / 2 000 Mo) que dans `geopol-data-worker`, avec un profil plus léger. Essayée en local sur de faux compteurs.

```bash
# A22 — Pression mémoire de chaque worker, lue dans son groupe de contrôle (cgroup v2) : le service geopol-worker est-il
# freiné par son plafond (MemoryHigh=1500M, MemoryMax=2000M) ? (audit fonctionnel, § 7, A20 ; 18/12/2026). LECTURE SEULE :
# fichiers du noyau sous /sys/fs/cgroup, « systemctl show », journal du noyau. Les compteurs partent du dernier démarrage
# de chaque service (au plus tard 04:00, heure du redémarrage quotidien). Écrit la synthèse à transmettre :
#   /var/www/geopol/data/references_202612/cgroups_<date>.txt
/usr/bin/python3 - <<'PY'
import os, re, subprocess, time
from datetime import datetime, timezone

NOW = datetime.now(timezone.utc)
CG = '/sys/fs/cgroup/system.slice'
DIR = '/var/www/geopol/data/references_202612'
os.makedirs(DIR, exist_ok=True)
OUT = f'{DIR}/cgroups_{NOW:%Y%m%d-%H%M}.txt'
UNITS = ['geopol-worker', 'geopol-data-worker', 'geopol-slow-worker', 'geopol-llm-worker', 'geopol-stream-worker',
         'geopol-tradebot-worker', 'geopol', 'geopol-bge-embed']

def read(path):
    try:
        return open(path).read().strip()
    except OSError:
        return None

def mo(v):
    if v is None:
        return '—'
    if v == 'max':
        return 'illimité'
    return f'{int(v) / 1e6:,.0f} Mo'.replace(',', ' ')

def kv(text):
    return dict(l.split(None, 1) for l in (text or '').splitlines() if ' ' in l)

def psi(text):
    """« some … total=µs » et « full … total=µs » → (avg60 some, avg60 full, total some µs, total full µs)."""
    d = {}
    for l in (text or '').splitlines():
        kind, *fields = l.split()
        d[kind] = dict(f.split('=') for f in fields)
    g = lambda k, f: float(d.get(k, {}).get(f, 'nan'))
    return g('some', 'avg60'), g('full', 'avg60'), g('some', 'total'), g('full', 'total')

out = [f'Relevé A22 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule ; compteurs depuis le dernier démarrage de chaque service)', '']
out.append('=== 1. Mémoire et freinage par service')
out.append('  service                  depuis  actuelle      pic   MemoryHigh  MemoryMax    swap   événements high / max / oom_kill   '
           'défauts majeurs')
rows = []
for u in UNITS:
    d = f'{CG}/{u}.service'
    if not os.path.isdir(d):
        out.append(f'  {u:24s} (pas de groupe de contrôle sous {CG})')
        continue
    show = dict(l.split('=', 1) for l in subprocess.run(['systemctl', 'show', u, '-p', 'ActiveEnterTimestampMonotonic,NRestarts'],
                                                         capture_output=True, text=True).stdout.splitlines() if '=' in l)
    try:
        up_s = time.clock_gettime(time.CLOCK_MONOTONIC) - int(show.get('ActiveEnterTimestampMonotonic', '0')) / 1e6
    except ValueError:
        up_s = float('nan')
    ev = kv(read(f'{d}/memory.events'))
    st = kv(read(f'{d}/memory.stat'))
    some60, full60, some_t, full_t = psi(read(f'{d}/memory.pressure'))
    rows.append((u, up_s, some60, full60, some_t, full_t))
    out.append(f'  {u:24s} {up_s / 3600:5.1f} h {mo(read(f"{d}/memory.current")):>9} {mo(read(f"{d}/memory.peak")):>9} '
               f'{mo(read(f"{d}/memory.high")):>11} {mo(read(f"{d}/memory.max")):>10} {mo(read(f"{d}/memory.swap.current")):>8}   '
               f'{ev.get("high", "?"):>10} / {ev.get("max", "?"):>6} / {ev.get("oom_kill", "?"):>4}   {st.get("pgmajfault", "?"):>12}')
out.append('  « high » : fois où le service a dépassé MemoryHigh et a été freiné (récupération forcée de mémoire) ; « max » : fois '
           'où il a touché MemoryMax ; « oom_kill » : processus tués par le noyau dans ce service. Défauts majeurs : pages '
           'relues depuis le disque ou le swap.')

out += ['', '=== 2. Temps passé bloqué sur la mémoire (pression, PSI)']
out.append('  service                  some (60 s)  full (60 s)   bloqué au total (some / full), en % du temps depuis le démarrage')
for u, up_s, some60, full60, some_t, full_t in rows:
    pct = lambda t: f'{100 * t / 1e6 / up_s:5.1f} %' if up_s and up_s == up_s and t == t else '  ?  '
    out.append(f'  {u:24s} {some60:10.1f} % {full60:10.1f} %   {pct(some_t)} / {pct(full_t)}')
g = psi(read('/proc/pressure/memory'))
out.append(f'  Machine entière : some {g[0]:.1f} %, full {g[1]:.1f} % (moyennes sur 60 s)')
out.append('  « some » : part du temps où au moins une tâche du service attend de la mémoire ; « full » : part du temps où '
           'toutes attendent (le service ne fait rien d\'autre).')

out += ['', '=== 3. Mémoire de la machine et arrêts du noyau']
mi = {l.split(':')[0]: int(l.split()[1]) for l in open('/proc/meminfo')}
out.append(f'  Disponible {mi["MemAvailable"] // 1024} Mo sur {mi["MemTotal"] // 1024} ; swap occupé '
           f'{(mi["SwapTotal"] - mi["SwapFree"]) // 1024} Mo sur {mi["SwapTotal"] // 1024}')
k = subprocess.run("journalctl -k --since '-7d' --no-pager 2>/dev/null | grep -icE 'out of memory|oom-kill|killed process'",
                   shell=True, capture_output=True, text=True).stdout.strip()
out.append(f'  Arrêts du noyau pour manque de mémoire sur 7 jours (journal du noyau) : {k or "0"}')

open(OUT, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('\n'.join(out))
print(f'\nSynthèse à transmettre : {OUT}')
PY
```

### A23 — Échantillons des workers pendant 10 minutes (18/12/2026 ; à une heure chargée)

Lecture seule. Elle lit les fichiers du noyau (cgroup, `/proc`) et pose toutes les 20 s la question `inspect active` aux workers, sans rien leur faire exécuter. Pendant 10 minutes, elle relève :
- pour chaque worker : mémoire, part du temps bloqué (PSI sur 10 s), nombre de freinages ;
- pour chaque processus : mémoire résidente et swap, et la tâche qu'il exécute.

Elle écrit `echantillons_<date>.txt` dans `/var/www/geopol/data/references_202612/`. C'est l'enquête approfondie sur les workers demandée par l'auteur le 18/12 (audit fonctionnel, § 7, B2.8). Elle dira quelles tâches tiennent la mémoire quand `geopol-worker` et `geopol-data-worker` sont freinés. Essayée en local sur de faux groupes de contrôle, avec de vrais processus, une tâche simulée et une vraie question à un Redis sans worker.

```bash
# A23 — Échantillons des workers pendant 10 minutes : mémoire et freinage de chaque service, mémoire de chaque processus
# et tâche qu'il exécute (audit fonctionnel, § 7, B2.8 ; 18/12/2026). LECTURE SEULE : fichiers du noyau (cgroup, /proc)
# et « inspect active » de Celery (une question aux workers toutes les 20 s, sans rien leur faire exécuter). Écrit la
# synthèse à transmettre :
#   /var/www/geopol/data/references_202612/echantillons_<date>.txt
# Durée : 10 minutes. À lancer de préférence à une heure chargée (en fin d'après-midi), loin du redémarrage de 04:00.
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import collections, os, statistics, time
from datetime import datetime, timezone
from celery import Celery

NOW = datetime.now(timezone.utc)
DIR = '/var/www/geopol/data/references_202612'
os.makedirs(DIR, exist_ok=True)
OUT = f'{DIR}/echantillons_{NOW:%Y%m%d-%H%M}.txt'
CG = '/sys/fs/cgroup/system.slice'
DURATION, STEP = 600, 20
UNITS = ['geopol-worker', 'geopol-data-worker', 'geopol-slow-worker', 'geopol-llm-worker', 'geopol-stream-worker',
         'geopol-tradebot-worker']
DETAIL = ('geopol-worker', 'geopol-data-worker')           # détail pas à pas : les deux services freinés (A22)
app = Celery('geopol', broker=os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0'))

def rd(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None

def full10(u):
    for l in (rd(f'{CG}/{u}.service/memory.pressure') or '').splitlines():
        if l.startswith('full'):
            return float(dict(f.split('=') for f in l.split()[1:])['avg10'])
    return float('nan')

def high_events(u):
    for l in (rd(f'{CG}/{u}.service/memory.events') or '').splitlines():
        if l.startswith('high '):
            return int(l.split()[1])
    return 0

def procs(u):
    pids = [int(x) for x in (rd(f'{CG}/{u}.service/cgroup.procs') or '').split()]
    res = []
    for pid in pids:
        st = dict(l.split(':', 1) for l in (rd(f'/proc/{pid}/status') or '').splitlines() if ':' in l)
        if not st:
            continue
        kb = lambda k: int(st.get(k, '0 kB').split()[0])
        res.append((pid, int(st.get('PPid', '0').strip()), (kb('VmRSS') + kb('VmSwap')) // 1024, kb('VmSwap') // 1024))
    return res

def active():
    try:
        r = app.control.inspect(timeout=3).active() or {}
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'
    return {t.get('worker_pid'): (t.get('name', '?'), t.get('time_start')) for ts in r.values() for t in (ts or [])}, None

out = [f'Relevé A23 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule ; {DURATION // 60} min, un échantillon toutes les {STEP} s)', '']
steps = []
prev = {u: high_events(u) for u in UNITS}
inspect_errors = collections.Counter()
end = time.time() + DURATION
while time.time() < end:
    t0 = time.time()
    act, err = active()
    if err:
        inspect_errors[err[:120]] += 1
        act = {}
    now = datetime.now(timezone.utc)
    step = {'t': now, 'units': {}}
    for u in UNITS:
        ps = procs(u)
        pids = {p[0] for p in ps}
        hi = high_events(u)
        children = []
        for pid, ppid, mem, swap in ps:
            role = 'parent' if ppid not in pids else 'enfant'
            name, started = act.get(pid, (None, None))
            age = (time.time() - started) if isinstance(started, (int, float)) else None
            children.append((pid, role, mem, swap, name, age))
        step['units'][u] = dict(mem=int(rd(f'{CG}/{u}.service/memory.current') or 0) // 1_000_000, full=full10(u),
                                dhigh=hi - prev[u], procs=children)
        prev[u] = hi
    steps.append(step)
    time.sleep(max(0.0, STEP - (time.time() - t0)))

if inspect_errors:
    out.append('« inspect active » en échec : ' + ' ; '.join(f'{e} (×{n})' for e, n in inspect_errors.items()))
    out.append('')

out.append('=== 1. Pas à pas : les deux services freinés (A22)')
out.append('  heure     service              mémoire  bloqué(10 s)  freinages | processus : Mo (dont swap) tâche en cours (depuis)')
for s in steps:
    for u in DETAIL:
        d = s['units'][u]
        ps = ' | '.join(f'{"P" if r == "parent" else "E"}{pid % 100000} {m}({sw}) {(n or "—").split(".")[-1][:28]}'
                        + (f' ({a:.0f} s)' if a is not None else '') for pid, r, m, sw, n, a in sorted(d['procs'], key=lambda x: x[1] != 'parent'))
        out.append(f'  {s["t"]:%H:%M:%S}  {u:20s} {d["mem"]:>6} Mo {d["full"]:9.1f} % {d["dhigh"]:>9}  | {ps}')

out += ['', '=== 2. Par service sur la période']
out.append('  service                  mémoire min-max      bloqué(10 s) moyen / max   freinages   processus (parent + enfants)')
for u in UNITS:
    mems = [s['units'][u]['mem'] for s in steps]
    fulls = [s['units'][u]['full'] for s in steps if s['units'][u]['full'] == s['units'][u]['full']]
    out.append(f'  {u:24s} {min(mems):>6} - {max(mems):<6} Mo   {statistics.mean(fulls) if fulls else float("nan"):6.1f} % / '
               f'{max(fulls) if fulls else float("nan"):5.1f} %   {sum(s["units"][u]["dhigh"] for s in steps):>9}   '
               f'{statistics.median(len(s["units"][u]["procs"]) for s in steps):.0f}')
    par = [p[2] for s in steps for p in s['units'][u]['procs'] if p[1] == 'parent']
    kid = [p[2] for s in steps for p in s['units'][u]['procs'] if p[1] == 'enfant']
    out.append(f'  {"":24s} parent {statistics.median(par) if par else 0:.0f} Mo ; enfant médian {statistics.median(kid) if kid else 0:.0f} Mo, '
               f'max {max(kid) if kid else 0} Mo (mémoire résidente + swap)')

out += ['', '=== 3. Tâches observées en cours : mémoire du processus qui les exécute, freinage du service pendant ce temps']
seen = collections.defaultdict(lambda: {'n': 0, 'mem': [], 'full': [], 'unit': None})
for s in steps:
    for u in UNITS:
        for pid, r, m, sw, n, a in s['units'][u]['procs']:
            if n:
                e = seen[n]
                e['n'] += 1; e['mem'].append(m); e['full'].append(s['units'][u]['full']); e['unit'] = u
out.append('  tâche                                                     service              échantillons  Mo max   bloqué moyen')
for n, e in sorted(seen.items(), key=lambda kv: -max(kv[1]['mem'])):
    out.append(f'  {n[-56:]:56s}  {e["unit"]:20s} {e["n"]:>10} {max(e["mem"]):>8} {statistics.mean(e["full"]):10.1f} %')

open(OUT, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('\n'.join(out[-30:]))
print(f'\nSynthèse à transmettre : {OUT} ({len(out)} lignes)')
PY
```

### A24 — Archiviste : bases, recherche plein texte, pré-calcul, cache (20/12/2026 ; avant l'arrêt du 21/12)

Lecture seule. Elle vérifie sur le serveur ce que la lecture du code ne peut pas trancher dans l'audit de l'Archiviste (audit fonctionnel, § 9) :
- les bases `archiviste_v4.db` (racine et `Flask/instance`), leurs tables, et `PRAGMA user_version` (2 si la reclassification a abouti, R3) ;
- le temps réel d'une recherche plein texte comme celle d'OMEGA, plafonné à 120 s (R2) ;
- dans `geopol-worker`, les « Erreur recherche documents » précédées d'une limite souple, et leur nombre depuis C1 (R2) ;
- les lignes des derniers passages du pré-calcul dans `geopol-data-worker` (R3), et les `[TQ:HELPER]` de `geopol-llm-worker` (R1) ;
- l'âge des clés `archiviste:tq:*` dans Redis et dans le Tier-2 (R1).

Elle écrit `archiviste_<date>.txt` dans `/var/www/geopol/data/references_202612/`. Essayée en local sur une vraie base SQLite de 30 000 sections, un faux journal, un faux `redis-cli` et un vrai Tier-2 ; l'interruption à 120 s est essayée à part. Durée : 1 à 3 minutes.

```bash
# A24 — Archiviste : base, recherche plein texte, pré-calcul des contextes temporels, cache (vérification de l'audit de
# l'Archiviste du 20/12/2026). LECTURE SEULE : bases SQLite ouvertes en lecture seule (mode=ro), Redis lu par SCAN, TTL
# et GET, journal lu. Une seule recherche plein texte réelle est chronométrée (plafond 120 s). Écrit un seul fichier,
# la synthèse à transmettre : /var/www/geopol/data/references_202612/archiviste_<date>.txt. Durée : 1 à 3 minutes.
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import collections, json, os, re, sqlite3, statistics, subprocess, sys, time
from datetime import datetime, timezone

ROOT = os.environ.get('A24_ROOT', '/var/www/geopol')
sys.path.insert(0, ROOT)
NOW = datetime.now(timezone.utc)
DIR = os.path.join(ROOT, 'data', 'references_202612')
os.makedirs(DIR, exist_ok=True)
OUT = f'{DIR}/archiviste_{NOW:%Y%m%d-%H%M}.txt'
out = [f'Relevé A24 du {NOW:%d/%m/%Y %H:%M} UTC (lecture seule)', '']
DAYS = 7
C1_DROPIN = '/etc/systemd/system/geopol-worker.service.d/zz-concurrence-audit.conf'
PREFIX = re.compile(r'^(\S+)\s+\S+\s+[^:\[]+(?:\[\d+\])?:\s?(.*)$')
SOFT = re.compile(r'Soft time limit \(([\d.]+)s\) exceeded for ([\w.]+)\[')
HARD = re.compile(r'Hard time limit \(([\d.]+)s\) exceeded for ([\w.]+)\[')


def ts_of(s):
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def journal(unit, since):
    p = subprocess.Popen(['journalctl', '-u', unit, '--since', since, '--no-pager', '-o', 'short-iso'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for raw in p.stdout:
        m = PREFIX.match(raw.rstrip('\n'))
        if m:
            t = ts_of(m.group(1))
            if t:
                yield t, m.group(2)


def mo(b):
    return '—' if b is None else f'{b / 1e6:,.1f} Mo'.replace(',', ' ')


# ── 1. Bases de l'Archiviste ─────────────────────────────────────────────────────────────────────────────────────────
out.append('=== 1. Bases archiviste_v4.db (le code actuel lit et écrit instance/archiviste_v4.db à la racine)')
main_db = None
for path in (os.path.join(ROOT, 'instance', 'archiviste_v4.db'), os.path.join(ROOT, 'Flask', 'instance', 'archiviste_v4.db'),
             os.path.join(ROOT, 'instance', 'archiviste.db'), os.path.join(ROOT, 'Flask', 'instance', 'archiviste.db')):
    if not os.path.exists(path):
        out.append(f'  {path} : absente')
        continue
    st = os.stat(path)
    out.append(f'  {path} : {mo(st.st_size)}, modifiée le {datetime.fromtimestamp(st.st_mtime, timezone.utc):%d/%m/%Y %H:%M} UTC')
    try:
        c = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=10)
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = []
        for t in tables:
            try:
                counts.append(f'{t} {c.execute(f"SELECT COUNT(*) FROM [{t}]").fetchone()[0]}')
            except sqlite3.Error as e:
                counts.append(f'{t} (échec : {e})')
        out.append(f'    PRAGMA user_version = {c.execute("PRAGMA user_version").fetchone()[0]} '
                   f'(version des détecteurs attendue par le code : 2)')
        out.append('    tables : ' + (', '.join(counts) if counts else 'aucune'))
        if 'document_content' in tables:
            r = c.execute("SELECT MIN(ingested_at), MAX(ingested_at), AVG(LENGTH(text_content)) FROM document_content").fetchone()
            out.append(f'    sections ingérées du {r[0]} au {r[1]} ; longueur moyenne du texte {r[2] or 0:.0f} caractères')
            if path.endswith(os.path.join('instance', 'archiviste_v4.db')) and os.sep + 'Flask' + os.sep not in path:
                main_db = path
        c.close()
    except sqlite3.Error as e:
        out.append(f'    ÉCHEC de lecture : {e}')

# ── 2. Coût d'une recherche plein texte, comme celle d'OMEGA ─────────────────────────────────────────────────────────
out += ['', '=== 2. Une recherche plein texte réelle (geopol_fold(text_content) LIKE, sans filtre de classe, comme '
        'omega_engine._search_precedent_documents quand la métrique n\'a pas de classe d\'actifs)']
if main_db:
    try:
        from Flask.archiviste_v4.core.database import fold_text
        c = sqlite3.connect(f'file:{main_db}?mode=ro', uri=True, timeout=10)
        c.create_function('geopol_fold', 1, fold_text, deterministic=True)
        deadline = time.monotonic() + 120
        c.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 100000)
        t0 = time.monotonic()
        try:
            n = c.execute("SELECT COUNT(*) FROM document_content WHERE geopol_fold(text_content) LIKE ?",
                          ('%petrole%',)).fetchone()[0]
            out.append(f'  « petrole » : {n} sections trouvées en {time.monotonic() - t0:.1f} s')
        except sqlite3.OperationalError as e:
            out.append(f'  interrompue après {time.monotonic() - t0:.0f} s ({e}) : plus de 120 s')
        c.close()
    except Exception as e:
        out.append(f'  ÉCHEC : {e}')
else:
    out.append('  base principale absente : non mesuré')

# ── 3. Erreurs de recherche dans geopol-worker et limites souples ────────────────────────────────────────────────────
c1 = datetime.fromtimestamp(os.stat(C1_DROPIN).st_mtime).astimezone() if os.path.exists(C1_DROPIN) else None
out += ['', f'=== 3. geopol-worker, {DAYS} jours : « Erreur recherche documents » et limites souples '
        f'(C1 : {c1:%d/%m %H:%M} heure du serveur)' if c1 else
        f'=== 3. geopol-worker, {DAYS} jours : « Erreur recherche documents » et limites souples (fichier C1 absent)']
errors, softs = [], []
for t, msg in journal('geopol-worker', f'-{DAYS}d'):
    if 'Erreur recherche documents' in msg:
        errors.append((t, msg[msg.find('Erreur recherche documents'):][:120]))
    m = SOFT.search(msg)
    if m:
        softs.append((t, m.group(2).rsplit('.', 1)[-1]))
per_day = collections.Counter(t.strftime('%m-%d') for t, _ in errors)
out.append(f'  erreurs : {len(errors)} ; par jour : ' + (', '.join(f'{d} {n}' for d, n in sorted(per_day.items())) or 'aucune'))
if c1:
    out.append(f'  avant C1 : {sum(1 for t, _ in errors if t < c1)} ; depuis C1 : {sum(1 for t, _ in errors if t >= c1)}')
out.append(f'  messages : ' + ', '.join(f'« {m} » ×{n}' for m, n in collections.Counter(m for _, m in errors).most_common(3)))
deltas = []
for t, _ in errors:
    prev = [(t - s).total_seconds() for s, _task in softs if 0 <= (t - s).total_seconds() <= 600]
    deltas.append(min(prev) if prev else None)
close = [d for d in deltas if d is not None and d <= 5]
out.append(f'  erreurs précédées d\'une limite souple du service dans les 5 s : {len(close)} sur {len(errors)} ; '
           f'dans les 10 min : {sum(1 for d in deltas if d is not None)}')
out.append(f'  limites souples du service : ' + ', '.join(f'{k} ×{v}' for k, v in collections.Counter(k for _, k in softs).most_common(5)))
for (t, _), d in list(zip(errors, deltas))[-8:]:
    out.append(f'    {t:%m-%d %H:%M:%S}  ' + (f'limite souple {d:.1f} s avant' if d is not None else 'aucune limite souple dans les 10 min'))

# ── 4. Pré-calcul des contextes temporels, geopol-data-worker, 48 h ──────────────────────────────────────────────────
out += ['', '=== 4. precompute_archiviste_contexts, geopol-data-worker, 48 h (lignes de la tâche et de l\'Archiviste)']
KEEP = re.compile(r'precompute_archiviste_contexts|\[ARCHIVISTE|ARCHIVISTE:PRE|sections reclass|temporal-query|\[TEMPORAL\]')
lines = [(t, msg) for t, msg in journal('geopol-data-worker', '-48h') if KEEP.search(msg)]
for t, msg in lines[-40:]:
    out.append(f'  {t:%m-%d %H:%M:%S} {re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}", "<id>", msg)[:200]}')
if not lines:
    out.append('  aucune ligne')

# ── 5. Consommateurs (Investo-mètre, Oracle, rapports) : geopol-llm-worker, 7 jours ──────────────────────────────────
out += ['', f'=== 5. [TQ:HELPER] dans geopol-llm-worker, {DAYS} jours']
tq = collections.Counter()
for t, msg in journal('geopol-llm-worker', f'-{DAYS}d'):
    if '[TQ:HELPER]' in msg:
        tq[re.sub(r"'[^']*'", "'…'", msg[msg.find('[TQ:HELPER]'):])[:110]] += 1
out += [f'  ×{n:<5} {m}' for m, n in tq.most_common(5)] or ['  aucune ligne']

# ── 6. Cache archiviste:tq:* (Redis, puis Tier-2) ────────────────────────────────────────────────────────────────────
out += ['', '=== 6. Cache des contextes temporels archiviste:tq:*']
def rc(*args):
    try:
        return subprocess.run(['redis-cli', *args], capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return ''
keys = [k for k in rc('--scan', '--pattern', 'archiviste:tq:*').splitlines() if k.strip()]
ages, fresh, tags, ttls = [], 0, collections.Counter(), []
for k in keys:
    ttls.append(int((rc('TTL', k).strip() or '-2')))
    try:
        v = json.loads(rc('GET', k) or 'null')
    except ValueError:
        v = None
    if isinstance(v, dict):
        ca = v.get('_cached_at')
        if ca:
            a = time.time() - float(ca)
            ages.append(a)
            fresh += a < 21600
        tags[(v.get('_tag') or 'sans étiquette (requête du site)').split(':')[0]] += 1
out.append(f'  Redis : {len(keys)} clés ; fraîches (< 6 h, seuil des lecteurs) : {fresh}')
if ages:
    out.append(f'  âge de la donnée : min {min(ages) / 3600:.1f} h, médiane {statistics.median(ages) / 3600:.1f} h, '
               f'max {max(ages) / 86400:.1f} j')
if ttls:
    out.append(f'  TTL Redis restant : min {min(ttls)} s, max {max(ttls)} s')
out.append('  origine : ' + (', '.join(f'{k} ×{v}' for k, v in tags.most_common()) or '—'))
t2 = os.path.join(ROOT, 'Flask', 'instance', 'redis_tier2.db')
if os.path.exists(t2):
    try:
        c = sqlite3.connect(f'file:{t2}?mode=ro', uri=True, timeout=10)
        rows = c.execute("SELECT ts FROM kv WHERE key >= 'archiviste:tq:' AND key < 'archiviste:tq;'").fetchall()
        a2 = [time.time() - r[0] for r in rows]
        out.append(f'  Tier-2 ({t2}) : {len(rows)} lignes' + (
            f' ; écrites il y a {min(a2) / 3600:.1f} h au plus récent, {max(a2) / 86400:.1f} j au plus ancien' if a2 else ''))
        c.close()
    except sqlite3.Error as e:
        out.append(f'  Tier-2 : ÉCHEC de lecture : {e}')
else:
    out.append(f'  Tier-2 : {t2} absente')

open(OUT, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('\n'.join(out))
print(f'\nSynthèse à transmettre : {OUT} ({len(out)} lignes)')
PY
```

### L6 — Contrôle du lot 6 (Archiviste) et du lot 5 (collecte RSS) après déploiement (20/12/2026)

Lecture seule, depuis le dernier dossier de déploiement :
- les passages du pré-calcul des contextes temporels ;
- l'avancement de la reclassification (`user_version`, position de reprise) ;
- les clés `archiviste:tq:*` : origine, âge, sources déclarées en échec ;
- les `[TQ:HELPER]` des consommateurs ;
- les passages de la collecte RSS.

Essayée en local sur une fausse base, un faux journal et un faux `redis-cli`.

Pour lancer le pré-calcul sans attendre son passage de :45 (il tourne dans `geopol-data-worker`) :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/celery -A Flask.celery_app call Flask.tasks.scheduled_tasks.precompute_archiviste_contexts --queue data
```

```bash
# L6 — Contrôle du lot 6 (Archiviste) et du lot 5 (collecte RSS) après déploiement (20/12/2026). LECTURE SEULE : base
# de l'Archiviste ouverte en lecture seule, Redis lu par SCAN et GET, journal lu depuis le dernier déploiement.
# Ne déclenche rien : pour lancer le pré-calcul sans attendre :45, voir la commande à part dans ETAT_AVANCEMENT.md.
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
import collections, json, os, re, sqlite3, subprocess, time
from datetime import datetime

ROOT = os.environ.get('L6_ROOT', '/var/www/geopol')
DEPLOY = os.environ.get('L6_DEPLOY', '/var/backups/geopol-deploy')
deploys = sorted(d for d in os.listdir(DEPLOY) if re.fullmatch(r'\d{8}-\d{6}', d))
since = datetime.strptime(deploys[-1], '%Y%m%d-%H%M%S')
S = since.strftime('%Y-%m-%d %H:%M:%S')
print(f'Contrôle L6 du {datetime.now():%d/%m/%Y %H:%M} (heure du serveur) ; journal depuis le déploiement {deploys[-1]}')

def journal(unit, pattern):
    out = subprocess.run(['journalctl', '-u', unit, '--since', S, '--no-pager', '-o', 'short-iso'],
                         capture_output=True, text=True, errors='replace').stdout.splitlines()
    rx = re.compile(pattern)
    return [l for l in out if rx.search(l)]

print('\n=== 1. Pré-calcul des contextes temporels (geopol-data-worker)')
lines = journal('geopol-data-worker', r'precompute_archiviste_contexts\[.*(received|succeeded|raised)|time limit .*precompute_archiviste|'
                r'\[ARCHIVISTE:PRE\]|\[ARCHIVISTE\] (Reclassement|\d+ sections)')
for l in lines[-25:]:
    print('  ' + re.sub(r'[0-9a-f]{8}-[0-9a-f-]{27}', '<id>', l)[:230])
if not lines:
    print('  aucune ligne : pas encore de passage depuis le déploiement (passages à :45 toutes les 6 h)')

print('\n=== 2. Reclassement des sections')
c = sqlite3.connect(f'file:{ROOT}/instance/archiviste_v4.db?mode=ro', uri=True, timeout=10)
uv = c.execute('PRAGMA user_version').fetchone()[0]
total = c.execute('SELECT COUNT(*), MAX(id) FROM document_content').fetchone()
try:
    prog = c.execute("SELECT value FROM archiviste_meta WHERE key LIKE 'reclassify_v%'").fetchone()
except sqlite3.Error:
    prog = None
done = c.execute('SELECT COUNT(*) FROM document_content WHERE id <= ?', (int(prog[0]),)).fetchone()[0] if prog else None
print(f'  user_version = {uv} (2 = terminé) ; {total[0]} sections ; '
      + (f'avancement : {done} sections reclassées, reprise après l\'identifiant {prog[0]}' if prog else
         ('aucune reprise en cours' if uv >= 2 else 'pas encore commencé')))

print('\n=== 3. Cache archiviste:tq:* (Redis)')
rc = lambda *a: subprocess.run(['redis-cli', *a], capture_output=True, text=True, timeout=60).stdout
keys = [k for k in rc('--scan', '--pattern', 'archiviste:tq:*').splitlines() if k.strip()]
tags, ages, errs = collections.Counter(), [], collections.Counter()
for k in keys:
    try:
        v = json.loads(rc('GET', k) or 'null')
    except ValueError:
        continue
    if isinstance(v, dict):
        tags[(v.get('_tag') or 'requête du site').split(':')[0]] += 1
        if v.get('_cached_at'):
            ages.append((time.time() - float(v['_cached_at'])) / 3600)
        for src in (v.get('source_errors') or {}):
            errs[src] += 1
print(f'  {len(keys)} clés ; origine : ' + (', '.join(f'{k} ×{n}' for k, n in tags.most_common()) or '—'))
if ages:
    print(f'  âge : {min(ages):.1f} h à {max(ages):.1f} h ; fraîches (< 6 h) : {sum(a < 6 for a in ages)}')
print('  sources déclarées en échec ou non disponibles : ' + (', '.join(f'{k} ×{n}' for k, n in errs.most_common()) or 'aucune'))

print('\n=== 4. Consommateurs (geopol-llm-worker) : [TQ:HELPER]')
tq = collections.Counter(re.sub(r"'[^']*'", "'…'", l[l.find('[TQ:HELPER]'):])[:100]
                         for l in journal('geopol-llm-worker', r'\[TQ:HELPER\]'))
print('\n'.join(f'  ×{n:<4} {m}' for m, n in tq.most_common(5)) or '  aucune ligne')

print('\n=== 5. Collecte RSS (lot 5, geopol-data-worker)')
rss = journal('geopol-data-worker', r'\[RSS\] paquet de|\[RSS\] \d+ flux dus|fetch_rss_auto\[.*(succeeded|raised)|time limit .*fetch_rss_auto')
for l in rss[-20:]:
    print('  ' + l[:230])
if not rss:
    print('  aucune ligne : pas encore de paquet ni de fin de passage depuis le déploiement (un passage toutes les 2 h)')
PY
```

### L7 — Contrôle du lot 7 après déploiement (20/12/2026)

Lecture seule, sur le journal de tous les services. Elle compte les messages d'A18 que le lot doit faire disparaître, 24 heures avant le déploiement et depuis : intervalle de RESONANCE, parenthèses de GDELT, 404 de Comext, argument `limit` d'OpenSanctions. Elle montre ensuite les dernières lignes utiles. RESONANCE tourne quatre fois par jour : attendre un passage. Essayée en local sur un faux journal.

```bash
# L7 — Contrôle du lot 7 après déploiement (20/12/2026). LECTURE SEULE : journal de tous les services depuis le dernier
# dossier de déploiement. Compte, avant et depuis le déploiement, les messages d'A18 que le lot doit faire disparaître,
# et montre les dernières lignes utiles (RESONANCE, GDELT des matériaux, Comext, sanctions).
cd /var/www/geopol && .venv/bin/python3 - <<'PY'
import os, re, subprocess
from datetime import datetime

DEPLOY = os.environ.get('L7_DEPLOY', '/var/backups/geopol-deploy')
deploys = sorted(d for d in os.listdir(DEPLOY) if re.fullmatch(r'\d{8}-\d{6}', d))
since = datetime.strptime(deploys[-1], '%Y%m%d-%H%M%S')
S = since.strftime('%Y-%m-%d %H:%M:%S')
units = ['geopol', 'geopol-worker', 'geopol-data-worker', 'geopol-slow-worker', 'geopol-llm-worker', 'geopol-tradebot-worker']
print(f'Contrôle L7 du {datetime.now():%d/%m/%Y %H:%M} (heure du serveur) ; déploiement {deploys[-1]}')

def lines(since_arg):
    args = ['journalctl', '--since', since_arg, '--no-pager', '-o', 'short-iso']
    for u in units:
        args += ['-u', u]
    return subprocess.run(args, capture_output=True, text=True, errors='replace').stdout.splitlines()

checks = [
    ('RESONANCE, intervalle en échec', r'\[RESONANCE\] media_(volume|sentiment).*interval'),
    ('GDELT, parenthèses refusées', r"Parentheses may only be used around OR'd"),
    ('Comext, 404 ds-045409', r'Statut 404 pour ds-045409'),
    ("OpenSanctions, argument 'limit'", r"unexpected keyword argument 'limit'"),
]
before = lines('-24h')
after = [l for l in lines(S) if l[:19].replace('T', ' ') >= S]
before = [l for l in before if l[:19].replace('T', ' ') < S]
print('\n=== 1. Messages qui doivent disparaître (24 h avant le déploiement → depuis)')
for label, pat in checks:
    rx = re.compile(pat)
    print(f'  {label:38s} {sum(1 for l in before if rx.search(l)):>6} → {sum(1 for l in after if rx.search(l)):>4}')

print('\n=== 2. Dernières lignes utiles depuis le déploiement')
useful = re.compile(r'\[RESONANCE\]|\[GDELT\].*(risk|risque|articles)|\[COMEXT\]|Eurostat Comext|\[SANCTIONS\]|resonance_compute\[.*(succeeded|raised)')
hits = [l for l in after if useful.search(l)]
for l in hits[-25:]:
    print('  ' + re.sub(r'[0-9a-f]{8}-[0-9a-f-]{27}', '<id>', l)[:220])
if not hits:
    print('  aucune ligne (RESONANCE tourne 4 fois par jour ; les autres tâches à leur rythme)')
PY
```

### T8 — Essais du lot 8 sur le serveur (20/12/2026)

Lecture seule. Aucune clé affichée (présence seulement ; la clé FRED est expurgée des messages d'erreur). Elle vérifie les séries FRED du lot (successeur du TED, précurseurs, taux) et écrit l'historique de calage du TED dans `/tmp/T8_ted_calage.csv`. Elle lit aussi la Bundesbank, la Banque de France et les caches obligataires. Elle interroge OpenSanctions, ATT&CK et OTX. Elle établit les pays des erreurs de la Banque mondiale et le format du service Open-WX (bouées). Enfin, elle lit la version d'AKShare, le BRI et le CAPE de R. Shiller. Essayée en local avec des doublures (FRED, Redis, journal).

```bash
# T8 — Essais du lot 8 (20/12/2026). LECTURE SEULE : aucune écriture en base ni dans Redis, aucune tâche lancée.
# Aucune clé n'est affichée : seulement « présente » ou « absente » (et les messages d'erreur sont expurgés de la clé FRED).
# Sorties : /tmp/T8.txt (ce qui s'affiche) et /tmp/T8_ted_calage.csv (séries FRED quotidiennes pour caler le successeur
# du TED sur 2008–2021). Merci de m'envoyer les deux fichiers.
cd /var/www/geopol && set -a && . ./.env && set +a && timeout 1200 .venv/bin/python3 - <<'PY' 2>&1 | tee /tmp/T8.txt
import csv, io, json, os, re, shutil, statistics, subprocess, threading, time
from collections import Counter
from datetime import datetime
import requests

UA = {'User-Agent': 'GEOPOL-Analytics/1.0'}
FRED_KEY = os.environ.get('FRED_API_KEY') or ''

def clean(msg):
    msg = str(msg)
    return msg.replace(FRED_KEY, '***') if FRED_KEY else msg

def get(url, **kw):
    kw.setdefault('timeout', 30)
    kw.setdefault('headers', UA)
    return requests.get(url, **kw)

def with_timeout(fn, seconds):
    box = {}
    def run():
        try:
            box['ok'] = fn()
        except Exception as e:
            box['err'] = f'{type(e).__name__}: {clean(e)[:300]}'
    t = threading.Thread(target=run, daemon=True)
    t.start(); t.join(seconds)
    if t.is_alive():
        return None, f'pas de réponse en {seconds} s'
    return box.get('ok'), box.get('err')

print(f'T8 du {datetime.now():%d/%m/%Y %H:%M} (heure du serveur)')

# ── 1. Clés (présence seulement) ─────────────────────────────────────────────────────────────────────────────────────
print('\n=== 1. Clés')
for k in ('FRED_API_KEY', 'OPENSANCTIONS_API_KEY', 'ALIENVAULT_OTX_API_KEY', 'OTX_API_KEY', 'BDF_API_KEY'):
    print(f'  {k:24s} {"présente" if os.environ.get(k) else "absente"}')

# ── 2. FRED : séries du lot 8 (API officielle, clé du serveur) ──────────────────────────────────────────────────────
print('\n=== 2. FRED : métadonnées et dernière observation')
SERIES = ['TEDRATE', 'DCPF3M', 'DCPN3M', 'DTB3', 'DTB4WK', 'SOFR', 'STLFSI4', 'NFCI', 'BAMLH0A0HYM2', 'T10Y2Y',
          'DGS3MO', 'DGS2', 'DGS5', 'DGS10', 'DGS30', 'VIXCLS',
          'IRLTLT01FRM156N', 'IRLTLT01DEM156N', 'IRLTLT01ITM156N', 'IRLTLT01ESM156N', 'IRLTLT01GBM156N',
          'IRLTLT01JPM156N', 'IRLTLT01CAM156N',
          'NETFI', 'BOPGSTB', 'TOTBKCR', 'CAPE', 'QUSPAM770A', 'CRDQUSAPABIS']
if not FRED_KEY:
    print('  clé FRED absente : section sautée')
else:
    for sid in SERIES:
        try:
            m = get('https://api.stlouisfed.org/fred/series',
                    params={'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json'}).json()
            if 'seriess' not in m:
                print(f'  {sid:18s} ABSENTE : {clean(m.get("error_message", m))[:120]}')
                continue
            s = m['seriess'][0]
            o = get('https://api.stlouisfed.org/fred/series/observations',
                    params={'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json',
                            'sort_order': 'desc', 'limit': 3}).json().get('observations', [])
            last = next((x for x in o if x.get('value') not in (None, '.')), None)
            print(f'  {sid:18s} {s.get("frequency_short", "?"):2s} {s.get("observation_start")} → '
                  f'{s.get("observation_end")} ; dernière {last["date"] + " = " + last["value"] if last else "aucune"} ; '
                  f'{s.get("units_short", "")} ; {s.get("title", "")[:70]}')
        except Exception as e:
            print(f'  {sid:18s} ERREUR {type(e).__name__}: {clean(e)[:150]}')
        time.sleep(0.6)

# ── 3. FRED : historique quotidien pour le calage (TEDRATE, DCPF3M, DCPN3M, DTB3) ───────────────────────────────────
print('\n=== 3. FRED : historique pour le calage du successeur du TED → /tmp/T8_ted_calage.csv')
hist = {}
if not FRED_KEY:
    print('  clé FRED absente : section sautée')
else:
    for sid in ('TEDRATE', 'DCPF3M', 'DCPN3M', 'DTB3'):
        try:
            obs = get('https://api.stlouisfed.org/fred/series/observations',
                      params={'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json',
                              'observation_start': '1997-01-01'}, timeout=60).json().get('observations', [])
            hist[sid] = {x['date']: float(x['value']) for x in obs if x.get('value') not in (None, '.')}
            d = sorted(hist[sid])
            print(f'  {sid:8s} {len(d)} valeurs, {d[0] if d else "-"} → {d[-1] if d else "-"}')
        except Exception as e:
            print(f'  {sid:8s} ERREUR {type(e).__name__}: {clean(e)[:150]}')
        time.sleep(0.6)
    dates = sorted(set().union(*[set(v) for v in hist.values()])) if hist else []
    with open('/tmp/T8_ted_calage.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['date', 'TEDRATE', 'DCPF3M', 'DCPN3M', 'DTB3'])
        for d in dates:
            w.writerow([d] + [hist.get(s, {}).get(d, '') for s in ('TEDRATE', 'DCPF3M', 'DCPN3M', 'DTB3')])
    print(f'  fichier écrit : {len(dates)} dates')
    both = [d for d in dates if '2008-01-01' <= d <= '2021-12-31'
            and all(d in hist.get(s, {}) for s in ('TEDRATE', 'DCPF3M', 'DTB3'))]
    if len(both) > 30:
        ted = [hist['TEDRATE'][d] for d in both]
        cp = [hist['DCPF3M'][d] - hist['DTB3'][d] for d in both]
        r = statistics.correlation(ted, cp)
        q = lambda xs: [round(statistics.quantiles(xs, n=20)[i], 3) for i in (0, 9, 15, 17, 18)]
        print(f'  2008–2021, jours communs : {len(both)} ; corrélation TED / (DCPF3M − DTB3) = {r:.3f}')
        print(f'  quantiles 5/50/80/90/95 % : TED {q(ted)} ; CP−Tbill {q(cp)}')

# ── 4. Taux quotidiens européens : Bundesbank et Banque de France ───────────────────────────────────────────────────
print('\n=== 4. Taux européens quotidiens')
try:
    r = get('https://api.statistiken.bundesbank.de/rest/data/BBSIS/'
            'D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A', params={'format': 'csv', 'lastNObservations': 3})
    rows = [l for l in r.text.splitlines() if re.match(r'^\d{4}-\d{2}-\d{2};', l)]
    print(f'  Bundesbank BBSIS (Bund 10 ans, courbe) : HTTP {r.status_code} ; {rows}')
except Exception as e:
    print(f'  Bundesbank : ERREUR {type(e).__name__}: {e}')
try:
    from Flask.modules.economic.connectors.bdf_webstat import get_tec_curve
    tec, err = with_timeout(get_tec_curve, 60)
    print(f'  Banque de France TEC : {err or {k: v for k, v in (tec or {}).items() if k in ("fr_2y", "fr_5y", "fr_10y", "fr_30y")}}')
except Exception as e:
    print(f'  Banque de France TEC : ERREUR {type(e).__name__}: {e}')

# ── 5. Ce que lisent aujourd'hui les signaux obligataires (Redis, lecture) ─────────────────────────────────────────
print('\n=== 5. Redis : caches lus par les signaux obligataires')
def rget(key):
    out = subprocess.run(['redis-cli', '--no-auth-warning', 'GET', key], capture_output=True, text=True, timeout=30).stdout
    try:
        return json.loads(out) if out.strip() else None
    except Exception:
        return out[:200]
for key in ('flux:macro:fred:treasury_curve', 'flux:macro:fred:sovereign_bonds', 'flux:macro:fred:risk'):
    v = rget(key)
    if not isinstance(v, dict):
        print(f'  {key} : {"absente" if v is None else type(v).__name__}')
        continue
    print(f'  {key} : clés {sorted(v)[:12]}')
    data = v.get('data', v)
    if isinstance(data, dict):
        for sid, d in list(data.items())[:14]:
            if isinstance(d, dict):
                print(f'     {sid:18s} latest_date={d.get("latest_date")} latest_value={d.get("latest_value")}')
v = rget('economic:bonds:signals')
if isinstance(v, dict):
    print(f'  economic:bonds:signals : clés {sorted(v)}')
    for k in ('bond_data', 'raw_data', 'yields', 'data'):
        if isinstance(v.get(k), dict):
            print(f'     {k} : {json.dumps(v[k], ensure_ascii=False)[:600]}')
    ss = v.get('stress_score')
    print(f'     stress_score : {json.dumps(ss, ensure_ascii=False)[:500]}')
    print(f'     horodatage : {v.get("timestamp") or v.get("computed_at") or v.get("updated_at")}')
else:
    print(f'  economic:bonds:signals : {"absente" if v is None else type(v).__name__}')

# ── 6. OpenSanctions (sans clé : statistiques publiées, fichiers locaux) ───────────────────────────────────────────
print('\n=== 6. OpenSanctions')
try:
    idx = get('https://data.opensanctions.org/datasets/latest/sanctions/index.json').json()
    st = get(idx['statistics_url']).json()
    top = [(c['code'], c['count']) for c in st['targets']['countries'][:8]]
    print(f'  jeu « sanctions » version {idx.get("version")} ; mis à jour {idx.get("updated_at")} ; '
          f'{st.get("target_count")} cibles ; pays en tête {top}')
    print(f'  fichiers : {[(r["name"], round(r["size"] / 1e6)) for r in idx["resources"]]} (Mo)')
except Exception as e:
    print(f'  ERREUR {type(e).__name__}: {e}')
bulk = 'Flask/security_governance/bulk_data'
if os.path.isdir(bulk):
    for fn in sorted(os.listdir(bulk)):
        p = os.path.join(bulk, fn)
        print(f'  local {fn} : {os.path.getsize(p) / 1e6:.1f} Mo, '
              f'modifié le {datetime.fromtimestamp(os.path.getmtime(p)):%d/%m/%Y %H:%M}')
else:
    print(f'  dossier local {bulk} absent')
du = shutil.disk_usage('/var/www/geopol')
print(f'  disque /var/www/geopol : {du.free / 1e9:.1f} Go libres sur {du.total / 1e9:.1f}')

# ── 7. Menaces APT : MITRE ATT&CK et OTX ─────────────────────────────────────────────────────────────────────────────
print('\n=== 7. MITRE ATT&CK et OTX')
try:
    ix = get('https://raw.githubusercontent.com/mitre-attack/attack-stix-data/master/index.json').json()
    for c in ix['collections']:
        v0 = c['versions'][0]
        print(f'  {c["name"]} {v0["version"]} ({v0["modified"][:10]}) {v0["url"]}')
except Exception as e:
    print(f'  ATT&CK : ERREUR {type(e).__name__}: {e}')
otx = os.environ.get('ALIENVAULT_OTX_API_KEY') or os.environ.get('OTX_API_KEY')
if otx:
    try:
        r = get('https://otx.alienvault.com/api/v1/pulses/subscribed', params={'limit': 1},
                headers={**UA, 'X-OTX-API-KEY': otx})
        print(f'  OTX : HTTP {r.status_code}')
    except Exception as e:
        print(f'  OTX : ERREUR {type(e).__name__}')
else:
    print('  OTX : clé absente')

# ── 8. Banque mondiale : quels pays reçoivent « parameter value is not valid » ? ─────────────────────────────────────
print('\n=== 8. Banque mondiale (indicateurs de gouvernance)')
units = ['geopol', 'geopol-worker', 'geopol-data-worker', 'geopol-slow-worker', 'geopol-llm-worker', 'geopol-tradebot-worker']
args = ['journalctl', '--since', '-3d', '--no-pager', '-o', 'cat']
for u in units:
    args += ['-u', u]
jl = subprocess.run(args, capture_output=True, text=True, errors='replace').stdout.splitlines()
pairs = Counter()
for l in jl:
    m = re.search(r'Erreur API (?:temporaire )?pour ([^/\s]+)/(\S+?):', l)
    if m:
        pairs[(m.group(1), m.group(2))] += 1
codes, inds = Counter(), Counter()
for (c, i), n in pairs.items():
    codes[c] += n
    inds[i] += n
print(f'  3 jours : {sum(pairs.values())} erreurs ; pays en tête {codes.most_common(15)}')
print(f'  indicateurs en tête {inds.most_common(8)}')
for c in [c for c, _ in codes.most_common(3)] or ['FR']:
    try:
        r = get(f'https://api.worldbank.org/v2/country/{c}/indicator/GOV_WGI_CC.EST',
                params={'format': 'json', 'per_page': 5, 'date': f'{datetime.now().year - 5}:{datetime.now().year - 1}'})
        print(f'  essai {c} : HTTP {r.status_code} ; {r.text[:160]}')
    except Exception as e:
        print(f'  essai {c} : ERREUR {type(e).__name__}: {e}')

# ── 9. Océan : service local Open-WX et fichier NDBC des dernières observations ─────────────────────────────────────
print('\n=== 9. Océan')
try:
    r = get('http://127.0.0.1:5580/api/noaa_weather/ndbc/stations', params={'limit': 3}, timeout=20)
    j = r.json()
    lst = j if isinstance(j, list) else next((j[k] for k in ('stations', 'data', 'items', 'results') if isinstance(j.get(k), list)), [])
    print(f'  Open-WX liste : HTTP {r.status_code} ; type {type(j).__name__} ; clés {list(j)[:8] if isinstance(j, dict) else "-"} ; '
          f'1er : {json.dumps(lst[:1], ensure_ascii=False)[:300]}')
    sid = None
    if lst and isinstance(lst[0], dict):
        sid = lst[0].get('station_id') or lst[0].get('id') or lst[0].get('station')
    if sid:
        r2 = get(f'http://127.0.0.1:5580/api/noaa_weather/ndbc/stations/{sid}', timeout=20)
        print(f'  Open-WX fiche {sid} : HTTP {r2.status_code} ; {r2.text[:700]}')
except Exception as e:
    print(f'  Open-WX : ERREUR {type(e).__name__}: {e}')
try:
    r = get('https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt')
    ls = r.text.splitlines()
    print(f'  NDBC latest_obs.txt : HTTP {r.status_code} ; {len(ls)} lignes ; {ls[2][:90] if len(ls) > 2 else ""}')
except Exception as e:
    print(f'  NDBC : ERREUR {type(e).__name__}: {e}')

# ── 10. AKShare : version et appel des contrats chinois ─────────────────────────────────────────────────────────────
print('\n=== 10. AKShare')
try:
    import inspect
    import akshare as ak
    print(f'  version {ak.__version__}')
    f = getattr(ak, 'futures_zh_spot', None)
    print(f'  futures_zh_spot : {inspect.signature(f) if f else "absente"}')
    if f:
        for kw in ({'symbol': '商品期货'}, {'symbol': 'RB0,CU0', 'market': 'CF', 'adjust': '0'}):
            df, err = with_timeout(lambda kw=kw: f(**kw), 45)
            print(f'  futures_zh_spot({kw}) : {err or (str(list(df.columns)) + " ; " + str(len(df)) + " lignes")}')
    for n in ('futures_zh_realtime', 'futures_zh_contract_realtime_sina', 'futures_main_sina', 'futures_symbol_mark'):
        print(f'  {n} : {"présente" if getattr(ak, n, None) else "absente"}')
except Exception as e:
    print(f'  ERREUR {type(e).__name__}: {e}')

# ── 11. Précurseurs hors FRED : BIS (écart crédit/PIB) et CAPE de Shiller ──────────────────────────────────────────
print('\n=== 11. Précurseurs hors FRED')
try:
    r = get('https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CREDIT_GAP/1.0/Q.US+FR+DE+CN+JP+GB.P.A.C',
            params={'format': 'csv', 'lastNObservations': 1})
    print(f'  BIS écart crédit/PIB : HTTP {r.status_code} ; {[l.split(",")[1] + " " + l.split(",")[11] + " " + l.split(",")[12] for l in r.text.splitlines()[1:]]}')
except Exception as e:
    print(f'  BIS : ERREUR {type(e).__name__}: {e}')
try:
    page = get('https://shillerdata.com/').text
    m = re.search(r'//img1\.wsimg\.com/[^"\s]+?/ie_data\.xls[^"\s]*', page)
    print(f'  shillerdata.com : lien ie_data.xls {"trouvé" if m else "absent"}')
    if m:
        r = get('https:' + m.group(0), timeout=60)
        print(f'  ie_data.xls : HTTP {r.status_code}, {len(r.content)} octets')
        try:
            import xlrd  # noqa: F401
            import pandas as pd
            x = pd.read_excel(io.BytesIO(r.content), sheet_name='Data', header=7)
            col = next((c for c in x.columns if str(c).strip().upper() == 'CAPE'), None)
            last = x.dropna(subset=[col]).iloc[-1] if col is not None else None
            print(f'  CAPE : dernière ligne {None if last is None else (last["Date"], round(float(last[col]), 2))}')
        except ImportError:
            print('  xlrd absent : lecture du fichier .xls impossible sans ajout de bibliothèque')
except Exception as e:
    print(f'  Shiller : ERREUR {type(e).__name__}: {e}')
print('\nFin de T8.')
PY
ls -l /tmp/T8.txt /tmp/T8_ted_calage.csv
```

### L8 — Contrôle du lot 8 après déploiement (20/12/2026)

Envoie une fois les six tâches du lot (les mêmes que le planificateur), attend six minutes, puis lit les clés écrites : taux datés, précurseurs, OpenSanctions, ATT&CK, menaces APT, océan. Elle lit aussi le journal depuis le déploiement (dont les erreurs de la Banque mondiale pour « other » et d'AKShare, attendues à 0), puis lit un contrat AKShare comme la collecte. Essayée en local avec des doublures.

```bash
# L8 — Contrôle du lot 8 après déploiement (20/12/2026).
# 1. Envoie les six tâches du lot aux workers (la seule action : les mêmes tâches que le planificateur, une fois).
# 2. Attend 6 minutes, puis LIT les clés Redis écrites et le journal depuis le déploiement. Aucune clé n'est affichée.
# Sortie : /tmp/L8.txt (à m'envoyer).
cd /var/www/geopol && set -a && . ./.env && set +a && timeout 1500 .venv/bin/python3 - <<'PY' 2>&1 | tee /tmp/L8.txt
import json, os, re, subprocess, time
from datetime import datetime

print(f'L8 du {datetime.now():%d/%m/%Y %H:%M} (heure du serveur)')
TASKS = [('Flask.tasks.scheduled_tasks.precompute_bond_signals', 'data'),
         ('Flask.tasks.scheduled_tasks.precompute_precursors', 'data'),
         ('tasks.security.refresh_opensanctions_snapshot', 'data'),
         ('tasks.security.refresh_attack_groups', 'data'),
         ('geopol.env.fetch_ocean', 'data')]
try:
    from Flask.celery_app import celery_app
    for name, q in TASKS:
        celery_app.send_task(name, queue=q)
        print(f'  envoyée : {name} (file {q})')
except Exception as e:
    print(f'  ERREUR envoi : {type(e).__name__}: {e}')

print('\nAttente de 6 minutes (les tâches APT suivent ATT&CK : envoyée après 3 minutes)…', flush=True)
time.sleep(180)
try:
    celery_app.send_task('tasks.security.refresh_apt_threats', queue='data')
    print('  envoyée : tasks.security.refresh_apt_threats (file data)', flush=True)
except Exception as e:
    print(f'  ERREUR envoi APT : {e}')
time.sleep(180)

def rget(key):
    out = subprocess.run(['redis-cli', '--no-auth-warning', 'GET', key], capture_output=True, text=True, timeout=60).stdout
    try:
        return json.loads(out) if out.strip() else None
    except Exception:
        return None

print('\n=== 1. Signaux obligataires (economic:bonds:signals)')
b = rget('economic:bonds:signals') or {}
print(f"  horodatage {b.get('timestamp')} ; stress {json.dumps(b.get('stress_score'), ensure_ascii=False)}")
for k, p in sorted((b.get('bond_points') or {}).items()):
    print(f"  {k:8s} {p['value']:.3f} au {p['date']} ({p['freq']}, {p['source']}, {p['series']})")
print(f"  périmés : {[(s['key'], s['date'], s['age_days']) for s in b.get('stale_points') or []]}")
print(f"  mensuels OCDE : {[(k, p['value'], p['date']) for k, p in sorted((b.get('monthly_reference') or {}).items())]}")
print(f"  plafonds : {b.get('ceiling_levels')} ; OAT-Bund {b.get('oat_bund_spread_bps')} pb")
print(f"  momentum : {b.get('momentum_reference')} ; 5 j avant = {(b.get('bonds') or {}).get('us_10y_5d_ago')}")
print(f"  CP − T-bill : {b.get('cp_tbill_spread')}")
print(f"  signaux : {[s.get('signal') for s in b.get('signals') or []]}")
d = rget('economic:bond_equity_divergence:signals') or {}
print(f"  divergence : score {d.get('score')} ; souverain {((d.get('components') or {}).get('sovereign') or {})}")

print('\n=== 2. Précurseurs (economic:precursors)')
p = rget('economic:precursors') or {}
print(f"  {p.get('measured')}/{p.get('total')} mesurés ; entrée moteur : {p.get('engine_input')} ; {p.get('timestamp')}")
for g, items in (p.get('indicators') or {}).items():
    for n, v in items.items():
        print(f"  {g}/{n} : {v.get('value')} au {v.get('date')} ({v.get('source')}) {v.get('reason') or ''}")

print('\n=== 3. OpenSanctions et résumé des sanctions')
s = rget('sec:opensanctions:snapshot') or {}
print(f"  instantané : version {s.get('version')} ; {s.get('target_count')} cibles ; {s.get('rows_read')} lignes ; "
      f"{len(s.get('recent') or [])} récentes ; construit {s.get('built_at')}")
for t in (s.get('recent') or [])[:3]:
    print(f"    {t.get('first_seen')} {t.get('schema')} {t.get('name')} {t.get('countries')} {t.get('programs')[:3]}")
ss = rget('sec:sanctions:summary') or {}
print(f"  résumé : {[(x.get('source'), x.get('status'), x.get('count')) for x in ss.get('sources_status') or []]}")

print('\n=== 4. Menaces APT (sec:attack:groups, sec:threats:apt)')
a = rget('sec:attack:groups') or {}
print(f"  ATT&CK : {a.get('source')} ; {len(a.get('groups') or [])} groupes")
t = rget('sec:threats:apt') or {}
print(f"  menaces : {t.get('count')} groupes ; source {t.get('source')} ; cités 30 j {t.get('groups_mentioned_30d')} ; "
      f"activité < 90 j {t.get('groups_active_90d')} ; erreur presse {t.get('press_error')} ; {t.get('timestamp')}")
for r in (t.get('data') or [])[:8]:
    print(f"    {r.get('attack_id')} {r.get('menace')} : techniques {r.get('techniques')}, activité {r.get('derniere_activite')} "
          f"({r.get('derniere_activite_source')}), presse {r.get('mentions_presse_30j')} / {r.get('derniere_mention_presse')}")

print('\n=== 5. Océan')
o = rget('env:ocean:summary') or {}
print(f"  {o.get('source')} ; {o.get('buoys_count')} stations, {o.get('sampled')} récentes, {o.get('readings_count')} mesures ; "
      f"{o.get('stats')} ; jusqu'à {o.get('observed_until')}")
print(f"  statut : {rget('env:ocean:status')}")

print('\n=== 6. Journal depuis le déploiement (erreurs des tâches du lot)')
DEPLOY = os.environ.get('L8_DEPLOY', '/var/backups/geopol-deploy')
deploys = sorted(x for x in os.listdir(DEPLOY) if re.fullmatch(r'\d{8}-\d{6}', x))
since = datetime.strptime(deploys[-1], '%Y%m%d-%H%M%S').strftime('%Y-%m-%d %H:%M:%S')
args = ['journalctl', '--since', since, '--no-pager', '-o', 'cat']
for u in ['geopol', 'geopol-worker', 'geopol-data-worker', 'geopol-slow-worker', 'geopol-llm-worker', 'geopol-tradebot-worker']:
    args += ['-u', u]
lines = subprocess.run(args, capture_output=True, text=True, errors='replace').stdout.splitlines()
pat = re.compile(r'\[BONDS\]|\[BED\]|Précurseurs|precompute_precursors|OPENSANCTIONS|OpenSanctions|ATT&CK|apt_threats|'
                 r'SEC:CELERY:APT|ENV:OCEAN|BUNDESBANK|\[WGI\]|Traceback', re.I)
wgi = sum(1 for l in lines if 'Erreur API pour other/' in l or 'Erreur API temporaire pour other/' in l)
akfail = sum(1 for l in lines if 'futures_zh_spot batch échoué' in l)
print(f'  Banque mondiale, « other » demandé : {wgi} fois (attendu : 0) ; AKShare futures_zh_spot en échec : {akfail} (attendu : 0)')
hits = [l for l in lines if pat.search(l)]
print(f'  déploiement {deploys[-1]} ; {len(hits)} lignes')
for l in hits[-40:]:
    print('   ', l[:220])
print('\n=== 7. AKShare : lecture individuelle d\'un contrat (cuivre), comme le fait la collecte')
try:
    import threading
    from Flask.modules.economic.connectors.akshare import AKShareConnector
    box = {}
    th = threading.Thread(target=lambda: box.setdefault('r', AKShareConnector().get_commodity_future('copper')), daemon=True)
    th.start(); th.join(60)
    r = box.get('r')
    print('  pas de réponse en 60 s' if r is None else
          f"  succès {r.get('success')} ; prix {r.get('price')} ; variation {r.get('change_percent')} ; source {r.get('source')} ; "
          f"erreur {r.get('error')}")
except Exception as e:
    print(f'  ERREUR {type(e).__name__}: {e}')
print('\nFin de L8.')
PY
```

### C1 — `geopol-worker` avec un seul processus enfant (18/12/2026 ; décision de l'auteur)

Réglage du serveur, réversible. Constat (audit fonctionnel, § 7, B2.9) :
- un enfant de `geopol-worker` qui a créé l'application occupe environ 1,35 Go, pour un service plafonné à 1 500 / 2 000 Mo ;
- avec trois enfants, le troisième crée l'application sous freinage et ses tâches sont tuées à leur limite ;
- la charge de la file `celery` représente environ 30 % d'un processus.

Sans argument, la commande n'affiche qu'un aperçu. `APPLIQUER=1 bash C1.sh` écrit un fichier de réglage à part (`zz-concurrence-audit.conf`) et recharge systemd. Le service n'est pas redémarré : c'est à faire à la main. Pour revenir en arrière, supprimer ce fichier, recharger, redémarrer. Si elle est appliquée, la dater dans l'audit des données : OMEGA, moins freiné, aurait des sorties plus fraîches pour les deux moteurs. Essayée en local avec un faux `systemctl` (trois écritures de la concurrence, et son absence, qui arrête tout).

```bash
# C1 — geopol-worker avec un seul processus enfant au lieu de trois (audit fonctionnel, § 7, B2.9 ; 18/12/2026).
# Constat (A22, A23) : chaque processus enfant de geopol-worker qui a créé l'application occupe environ 1,35 Go
# (mémoire résidente + swap), et le service est plafonné à 1 500 Mo (MemoryHigh) / 2 000 Mo (MemoryMax). Deux enfants
# chargés dépassent déjà le plafond ; le troisième crée l'application sous freinage, met des minutes, et ses tâches
# sont tuées à leur limite. Avec un seul enfant, le service tient sous son plafond.
#
# SANS ARGUMENT, LA COMMANDE NE CHANGE RIEN : elle lit la commande de lancement actuelle (systemctl show), affiche le
# fichier de réglage qu'elle écrirait, et s'arrête. Pour l'appliquer :   APPLIQUER=1 bash C1.sh
#   - écrit /etc/systemd/system/geopol-worker.service.d/zz-concurrence-audit.conf (un fichier à part, qui ne touche pas
#     aux autres réglages du service), recharge systemd, et NE redémarre PAS le service ;
#   - redémarrage ensuite à la main : sudo systemctl restart geopol-worker
# Pour revenir en arrière : sudo rm /etc/systemd/system/geopol-worker.service.d/zz-concurrence-audit.conf &&
#   sudo systemctl daemon-reload && sudo systemctl restart geopol-worker
UNIT=geopol-worker
CONC=${CONC:-1}
DROPIN=/etc/systemd/system/$UNIT.service.d/zz-concurrence-audit.conf
/usr/bin/python3 - "$UNIT" "$CONC" "$DROPIN" "${APPLIQUER:-0}" <<'PY'
import re, subprocess, sys
unit, conc, dropin, apply = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == '1'
raw = subprocess.run(['systemctl', 'show', unit, '-p', 'ExecStart', '--value'], capture_output=True, text=True).stdout
m = re.search(r'argv\[\]=(.*?) ; ignore_errors=', raw)
if not m:
    sys.exit(f'Commande de lancement introuvable dans « systemctl show » : {raw[:300]!r}. Rien n\'est écrit.')
argv = m.group(1)
new, n = re.subn(r'(--concurrency[= ]|-c ?)(\d+)', lambda x: x.group(1) + conc, argv)
if n != 1:
    sys.exit(f'Réglage de concurrence trouvé {n} fois dans : {argv}\nRien n\'est écrit.')
# Les « % » de la commande sont des caractères à transmettre tels quels (ex. worker@%h, que Celery remplace par le nom
# de la machine) : dans un fichier d'unité, ils s'écrivent « %% ».
content = '[Service]\nExecStart=\nExecStart=' + new.replace('%', '%%') + '\n'
print('Commande actuelle      :', argv)
print('Commande après réglage :', new)
print(f'\nFichier {dropin} :\n{content}')
if not apply:
    print('Rien n\'est écrit (aperçu). Pour appliquer : APPLIQUER=1 bash C1.sh')
    sys.exit(0)
subprocess.run(['sudo', 'mkdir', '-p', dropin.rsplit('/', 1)[0]], check=True)
subprocess.run(['sudo', 'tee', dropin], input=content, text=True, check=True, stdout=subprocess.DEVNULL)
subprocess.run(['sudo', 'systemctl', 'daemon-reload'], check=True)
check = subprocess.run(['systemctl', 'show', unit, '-p', 'ExecStart', '--value'], capture_output=True, text=True).stdout
ok = re.search(r'argv\[\]=(.*?) ; ignore_errors=', check)
print('Écrit. Commande que systemd lancera au prochain redémarrage :', ok.group(1) if ok else check[:300])
print('Redémarrage à faire à la main : sudo systemctl restart geopol-worker')
PY
```

## 7. Règles de travail (rappel)

**Partage des rôles** :
- L'auteur garde la vérification, la fusion et le déploiement.
- le développement se fait sans accès au serveur. L'auteur lance les commandes
  (`cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 …`) et renvoie les sorties.

**Git** :
- Commits et poussées sur la branche de travail seulement.
- Une PR seulement à la demande de l'auteur.
- La branche de données ne se fusionne jamais.

**Secrets** : identifiants BLS, `SEC_USER_AGENT`, clé de l'API Hang Seng, jeton Telegram.
- Ils restent dans le `.env` du serveur.
- Ils ne passent jamais par le chat ni par le dépôt.

**Accès refusés, à ne pas contourner** :
- HDX (pare-feu applicatif) ;
- ACLED (Cloudflare, 403) ;
- congress.gov (403) ;
- iShares (403) ;
- Euronext (protection contre les robots) ;
- Hang Seng (`/pub/subscription/`) ;
- SEC (403 sans identification) ;
- CrisisWatch (crisisgroup.org, 403).

**Méthode** (détail dans `REGLES_DU_PROJET.md`) :
- Données : une donnée absente reste absente ; une indication absente vaut mieux qu'une indication fausse.
- Tests :
  - un test de correction échoue d'abord sur l'ancien code ;
  - les doublures sont déclarées comme telles ;
  - aucun test n'est affaibli.
- Méthodologie :
  - en anglais, au présent ;
  - une ligne au Journal des méthodes (§08) à chaque changement de méthode.
- Compte rendu : dire ce qui n'a pas été vérifié, y compris ses propres erreurs.
