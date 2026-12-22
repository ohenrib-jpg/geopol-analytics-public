# Dashboard — proposition de refonte du bas de page et de la lecture d'ensemble

*25 octobre 2026 · page https://geopolanalytics.fr/dashboard · gabarit `templates/dashboard_analyses.html`*
*Complète la partie 5 de `AUDIT_DASHBOARD_2026-10.md`. C'est une **proposition à discuter**, pas une décision : rien de ce qui suit (hors correctif du § 1) n'est implémenté.*

---

## 1. Correctif livré : le retour de « Tableau » vers la figure (« Évolution émotionnelle »)

**Cause.** La grille qui héberge la figure déclarait `grid-template-columns: 1fr 220px`. Une colonne `1fr` ne descend jamais sous la largeur de son contenu : le tableau (20 colonnes, `white-space: nowrap`) l'élargissait, et la colonne centrale se mettait à défiler horizontalement. La barre d'outils de la figure cale ses boutons à droite : le bouton « Figure » (le retour) se retrouvait **à droite du bord de la colonne**.

Mesuré sur la vraie page, rendue dans Chromium, avec l'ancien code :

| Écran | Largeur de la colonne centrale | Largeur de son contenu | Bouton de retour |
|---|---|---|---|
| 15" (1366 px) | 856 px | 1598 px | x = 1341–1393 : **hors de la colonne et hors de l'écran** |
| 22" (1920 px) | 1410 px | 1598 px | x = 1341–1393 : visible, mais il faut faire défiler de 188 px |

C'est la raison pour laquelle le défaut se voyait sur un portable de 15" et pas (ou à peine) sur un écran plus grand.

**Correction.** Grilles en `minmax(0, 1fr)` (figure RSS et figure sociale) ; le sélecteur devient **deux boutons « Figure | Tableau »** toujours visibles, l'état actif marqué (`aria-pressed`), au lieu d'un bouton unique qui change de libellé ; une clé de traduction (`analyses.sf_view_plot_t`) dans les 5 langues.

**Preuve.** `node static/js/tests/browser/dashboard_sentiment_figure.check.js` rend la page réelle à 1366 et 1920 px : il **échoue sur l'ancien code** (défilement horizontal de 742 px à 1366 px, bouton de retour hors cadre) et passe sur le nouveau. Captures : `SNAPSHOOTS/audit-dashboard-2026-10/avant_tableau_sans_retour_1366.png` et `apres_tableau_retour_1366.png`. Limites : lignes de timeline fabriquées par le script (il prouve la mise en page, pas les données) ; Chromium seulement ; le script n'est pas dans la CI (il exige Playwright, Jinja et l'accès à jsdelivr). Contrôle des vraies valeurs : `curl -s 'https://geopolanalytics.fr/api/stats/timeline?days=30' | head -c 600`.

---

## 2. Ce que montre le bas de page aujourd'hui

Cinq colonnes, chargées à l'ouverture du tiroir (`refreshBottomPanels`). Pour chacune : ce qu'elle lit, ce qu'elle répète, ce qu'elle ne dit pas.

| Colonne | Source | Redondance avec le reste de la page | Ce qui manque |
|---|---|---|---|
| **Oracle events** | `/oracle/events` (8 premiers) | Aucune dans la page ; mais recouvre en partie les **signaux faibles** (`/signals/api/signals`), absents du dashboard | Pas de lien vers le détail, pas de date, pas de source ; confiance affichée en % sans intervalle |
| **Marchés** | `/economic/api/markets/indices` (6 indices) ou, par secteur / ticker, **une requête par symbole** (`/economic/api/markets/quote/<sym>`) | Le rail gauche « Marchés & Finance » lit la même famille d'indices | Pas d'horodatage du cours, pas de tendance, pas de statut (ouvert/fermé, différé) |
| **RSS récent** | `/api/articles?limit=8` (6 affichés) | Le rail droit « Veille RSS » montre les mêmes articles | Titre non traduit, **score NLP non affiché** (le champ `sentiment_score` est lu mais seulement transformé en point de couleur), source en 8 px |
| **Flux stratégiques** | `/flux-strategiques/api/materials?limit=6` (5 affichés) | Aucune | Un nom et un score ; rien sur la tendance, la concentration, le stress composite ni les alertes GDELT, que le module sait pourtant calculer |
| **OMEGA** | `/api/omega/situation` → `ds_agent_report.report` | **Doublon exact** : le panneau OMEGA du rail droit (`#omega-brief-text`) affiche le même texte, lu au même endroit. Ouvert, on voit le rapport deux fois, l'un au-dessus de l'autre | — |

Conclusion : une colonne est un doublon pur (OMEGA), deux sont des doublons partiels (RSS, marchés), une est à la fois utile et incomplète (Oracle events), une est pauvre au regard de ce que le module sait faire (flux stratégiques). Le tiroir répète donc plus qu'il n'apporte, et il le fait avec des polices de 7 à 9 px.

### Défauts de données relevés en chemin — corrigés le 25/10 (phase 1)

Ils violaient `REGLES_DU_PROJET.md` (« une donnée absente reste absente »). Les six sont corrigés (voir § 9) ; la description ci-dessous est celle de l'état avant correction.

1. **`/flux-strategiques/api/materials`** mélange deux natures de valeurs dans un même champ `score` : le score calculé (Redis) ou, à défaut, le **score statique du catalogue**, puis `0` (`redis_scores.get(code) or static_scores.get(code, 0)`). Le dashboard l'affiche comme un « risque » sans dire s'il est mesuré ou statique. Le `or` écrase aussi un vrai zéro calculé. Le paramètre `?limit=6` envoyé par le dashboard est **ignoré** : toute la liste est renvoyée, le navigateur en garde 5.
2. **Colonne Flux (JS)** : `risk = m.risk || m.score || 0` affiche un score absent comme `0`, en vert (le niveau « faible »).
3. **Colonne Oracle events** : `ev.confidence || 0` affiche une confiance absente comme « 0 % ».
4. **Colonne Marchés par secteur / ticker** : `q.change_pct || 0` affiche une variation absente comme « +0,00 % » (le même défaut avait été corrigé pour les lignes d'indices).
5. **`/investo-meter/api/macro-pulse`**, cache froid : renvoie `{'indicators': [], 'pulse_score': 0, 'warming': True}`. Le `0` est un score fabriqué ; le drapeau `warming` est là, mais le chiffre ne devrait pas l'être.
6. **Colonne RSS** : `sentiment_score || 0` classe un article sans score dans la couleur « neutre ».

---

## 3. Principes

1. **Une donnée, un emplacement.** Ce qui est dans un rail n'est pas redessiné en bas ; le bas apporte le détail, pas une copie.
2. **Chaque valeur publiée porte sa classe** (`REGLES_DU_PROJET.md`) : *mesurée* (source, date), *estimée* (méthode, bornes), *statique* (référence millésimée), *absente* (« n/d », jamais 0). En pratique : un horodatage ou un âge sur chaque bloc, et une pastille « statique » quand une valeur vient d'un catalogue.
3. **Trois écrans de référence, vérifiés à chaque étape** : 1366 px (portable 15"), 1600–1920 px (21–22"), 2560 px. Le contrôle ci-dessus est la base : on y ajoute les largeurs et les états (tiroir ouvert, onglet actif). Aucune zone tronquée ni défilement horizontal de la page à ces largeurs.
4. **Langues** : l'interface suit les 5 langues du système ; **les contenus produits par le DS_Agent restent en anglais**, et le disent (pastille « EN »). Les contenus tiers (titres d'articles) sont traduits à la volée (§ 5).
5. **Smart picking** : on branche ce qui a une valeur d'analyse pour un lecteur professionnel, pas tout ce qui existe.

---

## 4. Proposition : une « Console » à onglets et un bandeau-pouls

### 4.1 Structure

Le tiroir à cinq colonnes disparaît. Il est remplacé par deux éléments :

- un **bandeau-pouls** d'une ligne (≈ 28 px), toujours visible, qui remplace le tiroir fermé : OMEGA (niveau) · stress composite des flux · nombre de signaux actifs · 3–4 cours clés, **chacun avec son âge** (« il y a 12 min », grisé s'il dépasse son seuil de fraîcheur, « n/d » s'il manque) ;
- une **Console** : tiroir à onglets, hauteur à trois crans (fermé / 240 px / 480 px), qui **pousse la grille** au lieu de la recouvrir. Un seul onglet est chargé à la fois (aujourd'hui les cinq colonnes se chargent d'un coup).

```
1920 × 1080
┌ En-tête ──────────────────────────────────────────────────────────────────────────────────┐
├ Rail gauche ─┬ Centre : Synthèse / figures ───────────────────────────┬ Rail droit ───────┤
│ Oracle       │                                                        │ OMEGA (synthèse   │
│ Rapports IA  │                                                        │  3 lignes + « lire│
│ Marchés (5)  │                                                        │  la suite »)      │
│ Alertes      │                                                        │ Veille (compacte) │
├──────────────┴────────────────────────────────────────────────────────┴───────────────────┤
│ POULS  ● OMEGA élevé · Stress 62 ▲3 · 7 signaux · S&P −0,4 % (il y a 4 min) · Brent …      │
├ CONSOLE ▲▼  [ Veille ] [ Marchés ] [ Signaux & événements ] [ Flux stratégiques ]   ⤢  ✕ ──┤
│  (contenu de l'onglet, 240 ou 480 px, défilement interne, jamais de recouvrement)           │
└───────────────────────────────────────────────────────────────────────────────────────────┘

1366 × 768 : même structure ; rails repliables ; Console à 240 px au plus, onglets en icônes + libellé court.
```

### 4.2 Devenir de chaque bloc

| Bloc actuel | Devenir |
|---|---|
| Colonne OMEGA du bas | **Supprimée** (doublon). Le panneau du rail droit reste l'unique lieu ; son texte est limité à 3 lignes avec « lire la suite », pastille « EN », âge du rapport. |
| Colonne Oracle events | **Fusionnée** avec les signaux faibles dans l'onglet **Signaux & événements** (§ 4.3). |
| Colonne Marchés | Devient l'onglet **Marchés**, et **remplace** le contenu détaillé du rail gauche, qui se réduit à 5 lignes d'indices avec renvoi vers l'onglet (ou disparaît si tu préfères : décision 2). |
| Colonne RSS récent | Devient l'onglet **Veille**, **même composant** que « Veille RSS » du rail droit en version compacte (une seule logique, deux densités). |
| Colonne Flux stratégiques | Devient l'onglet **Flux stratégiques**, enrichi (§ 4.5). |

### 4.3 Onglet « Signaux & événements » (Oracle events + signaux faibles)

Deux sources de natures différentes, présentées dans **une seule liste triée par gravité**, avec leur origine toujours visible :

- **Événements Oracle** (`/oracle/events`) : événement détecté, type, lieu, confiance, nombre de signaux ;
- **Signaux faibles** (`/signals/api/signals`) : mesure, sujet, niveau, écart `z`, avec leur fiche de méthode et leurs limites (déjà fournies par l'API : `info.method`, `info.limits_fr`) ;
- **Événements datés** (`/signals/api/dated-events`) en frise courte, pour situer les signaux dans le temps.

Garde-fous : un signal en phase de chauffe (`warming: true`) l'indique au lieu d'afficher une liste vide ; la confiance Oracle absente s'affiche « n/d » ; un clic ouvre la série (`/signals/api/series`) ou la page du module. Je n'ai **pas** vérifié que les deux sources se rapportent aux mêmes sujets (lieux, thèmes) : le rapprochement visuel ne doit pas laisser croire à une corroboration qui n'est pas établie ; si la jointure n'est pas fondée, on garde deux colonnes dans l'onglet plutôt qu'une liste fusionnée (décision 3).

### 4.4 Onglet « Marchés » — professionnaliser sans étaler

Sous-onglets **Indices · Secteurs · Matières · Taux** + recherche de ticker. Chaque ligne : nom, dernier cours, variation du jour, **mini-courbe 5 jours**, **horodatage du cours**, statut (ouvert / fermé / différé) et origine de la valeur. Les indices sans cours (AKShare quand le quota du jour est épuisé) s'affichent « n/d — quota source épuisé », jamais « +0,00 % ». Les secteurs en bandeau de chaleur lisible (couleur ET signe, pas la couleur seule).

Réserve technique : les secteurs se chargent aujourd'hui **un symbole par requête** ; l'onglet suppose un point d'entrée **par lot** (`/economic/api/markets/quotes?symbols=…`), dont je n'ai pas vérifié l'existence (`/markets/summary` et `/markets/all-with-asia` existent, leur contenu exact reste à lire). Les mini-courbes s'appuieraient sur `/economic/markets/chart/<symbole>`, à vérifier aussi.

### 4.5 Onglet « Flux stratégiques »

Le module sait produire bien davantage que `/api/materials` : on choisit dans `/flux-strategiques/api/…` :

- `stress-index` : l'indice composite (valeur, tendance) en tête d'onglet, repris dans le bandeau-pouls ;
- `dashboard/cached` ou `dashboard/tier/<tier>` : matériaux les plus exposés, par niveau ;
- `gdelt/alerts` et `narrative-boosts` : alertes récentes, avec date ;
- `cache/freshness` : l'âge de chaque donnée, pour la pastille de fraîcheur.

Prérequis avant tout affichage : corriger les défauts 1 et 2 du § 2 (distinguer score calculé et score statique, ne jamais substituer 0). Je n'ai pas lu la forme exacte de ces réponses : le choix des champs se fera sur les vraies réponses, pas sur ma lecture du code.

### 4.6 Onglet « Veille » — le chantier jamais terminé

Une liste unique, avec pour chaque article : **titre dans la langue de l'interface** (§ 5), **source** lisible (taille de police ≥ 10 px), âge, **score NLP** (échelle à quatre niveaux du système, Négatif < Neutre − < Neutre + < Positif, avec la valeur numérique en infobulle), thème, lien. Filtres : thème, polarité, source. La couleur seule ne porte jamais la polarité (pastille + libellé).

---

## 5. Traduction « à la volée » des titres

Besoin : afficher les titres d'articles dans la langue choisie (5 langues) sans les stocker traduits. Trois voies, avec leurs coûts :

| Voie | Pour | Contre |
|---|---|---|
| **A. Navigateur** (API `Translator` de Chrome, locale, hors ligne) | Aucun coût serveur, rien à héberger, aucune donnée ne quitte le visiteur | Disponible seulement sur les navigateurs qui l'implémentent (à ma connaissance Chrome/Edge récents ; **à vérifier, je ne l'ai pas testée ici**) ; la qualité dépend du modèle du navigateur |
| **B. Serveur avec cache** (par article × langue, calculé à la première demande) | Même rendu partout ; le cache amortit le coût (on ne traduit que les ~20 titres affichés) | Il faut un moteur de traduction sur le serveur (CPU seul : 8 vCPU, sans GPU) ; consommation et file d'attente à surveiller |
| **C. LLM existant** (`llama_client`) | Rien de neuf à installer | Coût en appels LLM déjà budgétés (`llm_usage`) ; surdimensionné pour des titres |

**Recommandation** : **A d'abord**, avec repli automatique sur le titre d'origine, **B ensuite** seulement si la couverture navigateur déçoit. Dans tous les cas : un titre traduit porte la mention « traduit automatiquement » et l'original reste à un clic (c'est une traduction machine, pas un contenu éditorial) ; la langue source de l'article est indiquée.

Le rapport du DS_Agent n'est **pas** concerné : il reste en anglais, étiqueté, pour toutes les langues d'interface (principe 4). La même voie A pourra le traduire à la demande si tu le souhaites, avec la même mention.

---

## 6. Phasage proposé

| Phase | Contenu | Visible | Risque |
|---|---|---|---|
| **0 — fait** | Retour Tableau → Figure (§ 1) | Le bug disparaît | — |
| **1 — nettoyage** | Supprimer la colonne OMEGA du bas ; corriger les défauts 2, 3, 4 et 6 du § 2 ; polices ≥ 10 px dans le tiroir | Moins de répétition, plus de « 0 » trompeurs | Faible (JS et CSS) |
| **2 — Console** | Tiroir à onglets non recouvrant + bandeau-pouls ; onglets Veille et Marchés | Une page plus lisible à 1366 comme à 1920 | Moyen : déplacement de blocs ; contrôle visuel automatisé à étendre |
| **3 — données** | Corriger `/api/materials` (défaut 1) ; onglets Flux stratégiques et Signaux & événements ; point d'entrée par lot pour les cotations | Le panneau reflète enfin les capacités du système | Moyen : touche des API et des tests Python |
| **4 — langues** | Traduction des titres (voie A), mention « traduit automatiquement » | Lisible par les visiteurs non francophones | Faible à moyen selon la couverture navigateur |

**Critères d'acceptation** (chaque phase) : aucune zone tronquée ni défilement horizontal à 1366, 1600, 1920 et 2560 px (contrôle sur la **vraie page**, comme dans `static/js/tests/browser/`) ; chaque bloc vide dit pourquoi ; chaque valeur porte son âge ; aucun `|| 0`, `or 50` ni constante par défaut dans un calcul ou un affichage de mesure ; tests de correction qui échouent d'abord sur l'ancien code.

---

## 7. Décisions à prendre

1. **Phase 1 d'abord, ou refonte d'un bloc ?** Je recommande de lancer la phase 1 seule (petite, sans débat visuel), puis de trancher la Console sur maquette réelle.
2. **Rail gauche « Marchés & Finance »** : le réduire à 5 lignes renvoyant à l'onglet Marchés, ou le supprimer ?
3. **Oracle events + signaux faibles** : une liste fusionnée (si la jointure par sujet est fondée) ou deux colonnes côte à côte dans le même onglet ? À décider après lecture d'un échantillon réel des deux sources.
4. **Traduction** : voie A seule, ou A puis B ? Et le rapport DS_Agent : anglais seul, ou traduisible à la demande ?
5. **Bandeau-pouls** : quels 4 ou 5 chiffres, parmi OMEGA, stress composite, signaux actifs, cours clés ? Je propose OMEGA, stress, signaux, et deux cours.

---

## 8. Ce qui n'est pas vérifié

- **Aucune des API citées n'a été appelée en production** : leur forme vient du code (`Flask/oracle/routes.py`, `Flask/modules/weak_signals/routes.py`, `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/economic/…`). Les champs réels, leur fraîcheur et leur présence sont à constater avant la phase 3.
- Le contrôle navigateur n'a été joué que dans **Chromium** (pas Firefox ni Safari), avec des données de test, sur deux largeurs (1366 et 1920 px) ; 1600 et 2560 px restent à ajouter.
- La disponibilité de l'API `Translator` selon les navigateurs est une information de ma connaissance, **non testée**.
- Les défauts du § 2 sont lus dans le code ; je n'ai pas constaté leur effet sur le site en ligne.
- Les maquettes sont schématiques : aucune n'a été dessinée en HTML, ni validée sur écran.
- Les 181 tests JavaScript existants passent avant et après le correctif (`node --test static/js/tests/*.test.js`) ; la commande `node --test static/js/tests/` sans motif échoue (elle traite le dossier comme un module) : à corriger dans la documentation de l'audit (qui donne la commande fichier par fichier).

---

## 9. Phase 1 réalisée (25 octobre)

| Défaut / chantier | Correction | Preuve |
|---|---|---|
| 1 · `/api/materials` | `resolve_material_score` : calculé (Redis, avec `updated_at`) > statique > absent (`None`) ; champs `score_class` et `score_updated_at` ; tri avec absents en dernier ; `limit` honoré ; `hhi` absent = `None` | `Flask/fluxStrategiques/tests/test_materials_score_classes.py` : 5 tests échouent sur l'ancien code |
| 5 · `macro-pulse` | cache froid : `macro_pulse: null` + `warming: true` | `Flask/modules/investo_meter/tests/test_macro_pulse_warming.py` : échoue sur l'ancien code |
| 2, 3, 4, 6 · affichages | `n/d` pour confiance Oracle, score de flux, variation de cours (lignes d'indices et par secteur), score de sentiment ; pastille creuse pour un article sans score ; un score statique est marqué « stat. » | `static/js/tests/browser/dashboard_absent_values.check.js` : 14 constats en échec sur l'ancien code, aucun sur le nouveau |
| Même défaut, autres sites | Le motif `sentiment_score \|\| 0` rangeait les articles sans score « neutre » dans les courbes par jour, les KPI de repli, le rail droit et le centre de presse ; la moyenne du widget Investo comptait un pays sans risque pour 0 | idem (compteur `#ra-total`, `#rss-articles-list`, `#inv-w-risk`) |
| Doublon OMEGA | colonne OMEGA du tiroir supprimée (4 colonnes) ; le texte n'est plus affiché qu'une fois | idem |
| Polices du tiroir | ≥ 10 px (tiroir 240 px de haut) | idem |

**Non corrigé, signalé.**

- Code mort : `refreshArticlesCorrection` (jamais appelée, son élément n'existe plus) et le rendu de la liste Oracle du rail gauche (`#oracle-events-list` absent : la fonction s'arrête avant) portent le même motif `|| 0` ; je n'y ai pas touché (non testables) : à supprimer en phase 4.
- Restent à examiner : `(c.score||0).toFixed(2)` (résonances), les replis `|| 0` des parts de sentiment par thème (`t.sentiment_positive || t.pos_pct …`) et `stats.conflicts||0`. Ce sont des affichages de comptes ou de parts, pas lus ligne par ligne.
- `sendRobertaFeedback` envoie désormais `unscored` comme sentiment prédit d'un article sans score (au lieu d'une catégorie « neutre » inventée) ; le serveur stocke ce champ sans le lire, mais je n'ai pas vérifié l'entraînement hors du code lu.
- Traductions ES, RU et ZH des trois clés ajoutées (`flux_static_tag`, `flux_static_title`, `flux_computed_title`) : de moi, à faire relire par un locuteur.
- Les contrôles navigateur ne sont pas dans la CI ; les API y sont simulées. Les tests Python utilisent des doublures de Redis et du catalogue : ils prouvent la logique, pas les valeurs du serveur (contrôle : `curl -s http://127.0.0.1:5000/flux-strategiques/api/materials | python3 -m json.tool | head -40`).

---

## 10. Échantillon réel des deux sources (relevé du 26/10/2026, 00:49 UTC pour Oracle, 25/10 23:49 UTC pour les signaux)

Source : sortie de `curl -s https://geopolanalytics.fr/oracle/events` et de `curl -s https://geopolanalytics.fr/signals/api/signals`, collée par vous. Ce sont les deux seuls relevés lus : un instantané, pas une statistique.

### Oracle events

| Constat | Détail |
|---|---|
| **Le tiroir ne montre que de la radio** | Sur 20 événements renvoyés (sur `total_active` = 144), **19 sont des `radio_surge_*`** (anomalies radio HF) et un seul est un événement d'actualité (« Attaques de drones et missiles Houthis »). Les 8 premiers, ceux que le tiroir affiche (`slice(0, 8)`), sont **tous radio**. Les trois événements d'actualité les plus forts (confiance 0,9 : Houthis à Riyad, Kharkiv) ne sont que dans `summary.top_events`, que le dashboard ne lit pas |
| **La « confiance » radio est une constante, pas une mesure** | Les 19 événements radio ont tous `confidence: 0.88`. Cause (`Flask/tasks/sdr_tasks.py`) : une table fixe niveau → confiance (`major` 0,80, `moderate` 0,65, `minor` 0,50), multipliée par 1,1 si l'anomalie est confirmée dans plusieurs régions, par 0,5 sinon ; `upsert_event` conserve ensuite le **maximum** (elle ne redescend jamais). 88 % veut dire « niveau majeur, confirmé dans plusieurs régions » ; ce n'est pas une probabilité |
| **Le libellé et les signaux se contredisent** | Le libellé est figé à la création (`upsert_event` met à jour `signals` et la confiance, pas `label`) alors que `signals` reflète le dernier relevé. Ex. 7847 : libellé « ×3.33 baseline, majeure », signaux `ratio:2.0`, `level:moderate` ; 7849 : libellé « ×0.0 baseline, mineure », signaux `ratio:3.33`, `level:major` |
| **La localisation est très imprécise** | `triang_conf_km` va de 1 152 à 8 172 km. Ex. 7842 : zone « Europe », point 63,4°N 27,9°E, **± 8 172 km**. Un rayon de cette taille ne soutient pas un nom de zone |
| **Ce qui est exploitable** | `created_at`, `age_days`, `half_life_days`, `signals_24h` et `signals_prev_7d` (la tendance : 0 sur les 7 jours précédents pour presque tous), `persistence_score`, `importance_level`, `type`, `article_count` |

### Signaux faibles

Quatre événements, tous sur le jour **en cours** (`quality.partial: true` pour les quatre ; référence arrêtée au 24/10) :

- `mkt.bond_equity_divergence` (z = −8,0, niveau *extreme*) et `log.lsi_component` (z = −7,4, *extreme*, écart plancher appliqué) : **indices dérivés**. Leur fiche dit elle-même : « il recombine d'autres mesures et ne confirme aucun autre signal » ;
- deux `med.theme_share` (thèmes `nuclear` et `china`, niveau *watch*, z ≈ −3,4) : parts de thème dans la presse analysée.

### Conséquence pour la décision 3

**Aucune clé commune** : les sujets Oracle sont des lieux, des fréquences ou des acteurs (« Atlantique Nord », « Houthis ») ; ceux des signaux sont `system:*` et `theme:*`. Une liste fusionnée triée par gravité n'a donc aucun fondement : elle suggérerait une corroboration inexistante, d'autant que deux des quatre signaux déclarent ne rien corroborer. **Décision : deux colonnes côte à côte, jamais fusionnées**, chacune avec son vocabulaire (« événements détectés » / « écarts statistiques »).

### Règles qui en découlent pour l'onglet « Signaux & événements » (phase 3)

1. **Séparer les familles d'Oracle** : actualité (articles) d'un côté ; radio HF de l'autre, repliée avec son compte (19 sur 20 aujourd'hui) ; sinon les événements d'actualité sont noyés.
2. **Pas de pourcentage pour la radio** : afficher le niveau (majeur / modéré / mineur) et l'écart au niveau de base (`ratio`) lu dans `signals`, pas le libellé figé. La « confiance » reste affichée pour les événements d'actualité seulement, après lecture de la façon dont elle est calculée.
3. **Dater** chaque événement (âge) et montrer la tendance `signals_24h` / `signals_prev_7d`.
4. **Localisation = intervalle** : afficher la zone **et** son rayon « ± N km », tels que les publie le module SDR (décision du 26/10 : aucun seuil ni correction du dashboard).
5. **Signaux** : afficher « jour partiel » quand `quality.partial` est vrai, la pastille « dérivé — ne confirme rien » quand `derived` est vrai, la méthode et les limites déjà fournies par l'API.
6. Corriger à la source ce qui peut l'être (constat hors dashboard, à décider) : libellé non mis à jour par `upsert_event` ; confiance conservée au maximum.

### Décisions du 26/10 (récapitulatif)

| # | Décision | Statut |
|---|---|---|
| 1 | Phase 1 seule d'abord | fait (PR #146) |
| 2 | Rail gauche « Marchés » supprimé **en phase 2, avec le bandeau-pouls** | adopté |
| 3 | Deux colonnes côte à côte, jamais fusionnées | adopté, fondé sur § 10 |
| 4 | Traduction : voie A (navigateur) puis B (serveur avec cache) ; rapport DS_Agent traduisible à la demande | adopté |
| 5 | Bandeau-pouls : OMEGA, stress, signaux, deux cours ; cours = indices actions cotés, meilleurs et pires du jour, heure du cours et statut affichés | adopté ; règles du classement à préciser en phase 2 |
| — | Une PR par phase ; déploiement à la fin de toutes les phases | adopté |

---

## 11. Phase 2 réalisée (26 octobre) : Console, bandeau-pouls, onglets Veille et Marchés

| Élément | Réalisé | Preuve |
|---|---|---|
| **Bandeau-pouls** (une ligne, toujours visible) | niveau OMEGA · stress composite · nombre de signaux faibles · **2 meilleurs et 2 pires cours** parmi les 9 grands indices actions cotés, avec l'âge du relevé | `dashboard_console.check.js` ; `market_pulse.test.js` (10 tests) |
| **Console** à 4 onglets (Veille, Marchés, Signaux & événements, Flux stratégiques) | tiroir à 240 / 480 px qui **pousse** la grille ; clavier (flèches, Échap) ; état mémorisé ; un seul onglet chargé à la fois | idem, à 1366, 1920 et 2560 px |
| **Veille** | NLP à quatre niveaux + score, source, âge ; filtres de polarité (dont « n/d ») et de source ; liens limités à http(s) | idem |
| **Marchés** | indices cotés avec âge du relevé ; pastilles par secteur ; recherche de ticker ; **« Ma liste »** (la liste de suivi que montrait le bloc du rail gauche) si elle n'est pas vide | idem |
| Rail gauche | bloc « Marchés » supprimé (décision du 26/10) | idem |
| Signaux & événements, Flux | contenu inchangé (événements Oracle, matériaux) : l'enrichissement est la phase 3 | — |

**Règles du classement des cours** (`static/js/dashboard/market_pulse.js`) : univers = `^GSPC, ^DJI, ^IXIC, ^FCHI, ^GDAXI, ^FTSE, ^N225, 000001.SS, ^HSI` ; un indice sans cours ou sans variation n'entre pas (jamais lu comme 0) ; jamais deux fois le même ; moins de quatre candidats : on montre ce qu'on a ; un membre n'est remplacé que si l'entrant le dépasse de plus de 0,15 point (le bandeau ne change pas à chaque rafraîchissement).

**Écart au plan.** Le plan prévoyait « statut ouvert / fermé » à côté de l'heure du cours. Le système n'a ni calendrier de bourses ni horodatage de cotation : l'âge affiché est celui du **relevé du cache** (`cached_at`, lu comme UTC quand il n'a pas de fuseau), pas celui de la séance. Un relevé de plus de 36 h est signalé en orange. Un statut ouvert/fermé supposerait un calendrier par place (fériés compris), que je n'ai pas construit.

### Défauts trouvés et corrigés en chemin

1. **`/economic/api/markets/quote`** : variation à `0.0` sans clôture précédente, et `_safe(...)` = 0 pour les actions A chinoises : le « +0,00 % » de la phase 1 venait en fait du serveur. Corrigé (null) ; 2 tests échouaient sur l'ancien code.
2. **Mise en page à 1366 px (présent sur `main`)** : l'en-tête passe à deux lignes (64 px) alors que la grille supposait 44 px : la page débordait de 20 px et le bas (bouton du tiroir) sortait de l'écran. Mesuré sur `main` : grille 64→764, bouton 764→788 pour un écran de 768 px. La hauteur est maintenant mesurée (`--header-h`).
3. **Bandeau défilant fixe** (`#ticker-banner`, 27 px) : il recouvrait le bas de la page, donc l'ancien bouton du tiroir (mesuré à 1920 : bandeau 1053→1080, bouton 1056→1080). La grille retranche `--ticker-height`, publié par `ticker-banner.js`.
4. **`_marketRow`** lisait le champ `change` (variation absolue possible) comme un pourcentage ; plus utilisée, supprimée. Les lignes de la liste de suivi lisent le pourcentage seulement.
5. Une flèche ▲/▼ de 9 px, détectée par le contrôle (règle des 10 px) : corrigée.

### Constats non corrigés, à trancher

- **Indice de stress des flux** (`stress_index.py`) : sans aucune source disponible, le score publié vaut **0**, et chaque composante absente est publiée avec `normalized: 50.0`. Le bandeau affiche n/d dans ce cas (il lit `available_sources`). Le corriger à la source changerait une entrée de l'Investo-meter : `service.py:714` lit `stress_data.get('score') or stress_data.get('value', 50)` et l'injecte dans le risque pays (poids 5 %) : un score 0 deviendrait **50**. Les deux sont à corriger ensemble ; décision à prendre (REGLES_DU_PROJET.md : changement d'entrée d'un moteur, à dater et consigner).
- `market_service.get_index` : `trend` vaut `'down'` pour une variation nulle (`'up' if change > 0 else 'down'`) ; non affiché par le dashboard.
- Pas de sparklines ni de point d'entrée par lot pour les cours par secteur (une requête par symbole, comme avant) : reporté à la phase 3. La route d'historique (`/history/<symbole>`) m'a l'air de solliciter yFinance en direct ; je ne l'ai pas lue en détail.
- La Console montre encore les événements Oracle tels qu'ils sont (19 sur 20 radio, « confiance » constante) : phase 3, selon le § 10.

### Non vérifié

- Aucune API de production appelée ; réponses simulées dans les contrôles. Les âges dépendent du fuseau du serveur (horodatages sans fuseau lus comme UTC).
- Chromium seulement ; trois largeurs (1366, 1920, 2560 px) ; les écrans étroits (< 1100 px) et tactiles ne sont pas vérifiés (le bandeau défile horizontalement dans son cadre).
- Traductions ES, RU et ZH des 30 nouvelles clés : de moi, à faire relire.
- Contrôles navigateur hors CI (Playwright, Jinja, jsdelivr) ; tests node et Python dans la CI.

---

## 12. Phase 3 réalisée (26 octobre) : sources corrigées, onglets Signaux & événements et Flux, cotations en lot

Règle posée le 26/10 : **vérité des données, pas de données fabriquées, et les affichages d'une même source disent la même chose : on corrige la source.**

### Sources corrigées

| Source | Défaut | Correction | Preuve |
|---|---|---|---|
| **Indice de stress** (`stress_index.py`) | score 0 sans source ; composantes absentes publiées à `normalized: 50.0` ; Fear & Greed sans valeur lu 50 et compté comme source ; `a or b` perdait un spread ou un ton égal à 0 ; composante « sentiment marché » qui lit en fait le Fear & Greed **crypto** | sans source : `success: False`, `score: None`, niveau `UNKNOWN` ; composantes absentes à `None` ; helper `_num` sans `or` ; `data_quality.coverage` ; étiquette `fear_greed_crypto` | `test_stress_index_truth.py` : 5 échouent sur l'ancien code |
| **Tâche `compute_stress_index`** | un échec n'écrivait rien : la dernière valeur restait servie jusqu'à 7 h | l'échec est publié ; rien n'est ajouté à la série historique | `test_stress_index_task.py` : 1 échoue sur l'ancien code |
| **Investo-meter, risque pays** | `stress.get('score') or … 50` et `fg.get('score') or fg.get('value', 50)` : une absence entrait dans le composite pour 50 (poids 5 % chacun) ; un score de 0 était écrasé | composante absente (poids renormalisés) ; un 0 mesuré reste 0 ; compatible avec les anciens caches (`available_sources == 0`) | `test_risk_stress_fear_greed_truth.py` : 6 échouent sur l'ancien code |
| **Cotations** (`/quote`, `/quotes`) | aucun cache (9 appels yFinance en direct par clic et par visiteur) ; aucun horodatage | cache serveur de 60 s partagé (un échec n'est jamais gardé) ; `fetched_at` en UTC ; `/quotes?symbols=…` jusqu'à 20 symboles, mêmes règles | `test_quote_cache_batch.py` : 9 échouent sur l'ancien code |
| **Widget de stress** (`stress_index_widget.js`) | `|| 0` sur les composantes absentes | « n/d » ; **aucune page ne charge ce widget** : non vérifié en situation | revue de code seulement |

Le Trade-Bot n'est pas concerné : il ne lit pas le stress, et ne lit de l'Investo-meter que la composante « corruption » (`risk_breakdown.corruption`). Le changement est daté (26/10/2026) au journal des méthodes.

### Console

| Élément | Réalisé | Preuve |
|---|---|---|
| **Signaux & événements** | **deux colonnes, jamais fusionnées** ; événements : actualité d'abord (dont les « à la une » du résumé, absents de la liste récente), anomalies radio **repliées** avec leur compte et leurs niveaux ; plausibilité marquée « modèle » ; âge (`age_days`) et tendance (24 h contre la moyenne des 7 jours précédents) ; **radio : niveau et rapport lus dans les signaux du dernier relevé** (le libellé est figé à la création), pas de pourcentage ; **zone et rayon de triangulation tels que les publie le module SDR**, côte à côte, sans seuil ni correction du dashboard (décision du 26/10 : données du module SDR exclusivement ; le rayon de 1 000 à 8 000 km se lit à côté du nom de zone) ; écarts statistiques avec « jour partiel », « dérivé » (ne confirme rien), méthode et limites dépliables | `signals_view.test.js` (11 tests sur les **relevés réels** `static/js/tests/fixtures/oracle_events_2026-10-26.json` et `signals_2026-10-25.json`) ; `dashboard_console.check.js` |
| **Flux stratégiques** | bloc de stress composite (valeur, niveau, sources, âge, composantes ; « n/d » sans source) puis matériaux avec leur classe | idem |
| **Marchés** | secteurs en **un seul appel groupé**, chaque cours avec son âge ; lien « ↗ » vers le graphique en chandeliers du module Économie (`/economic/markets/chart/<symbole>`) | idem |

### Écart au plan, reste à faire

- **Sparklines** : réalisées ensuite, voir §13. (Texte d'origine : non réalisées.) Les chandeliers sont accessibles par le lien « ↗ » ; une mini-courbe par ligne demande une source d'historique mise en cache (la route `/history/<symbole>` m'a l'air de solliciter yFinance en direct : non lue en détail).
- **Alertes des flux** : réalisées ensuite, voir §14 (la route `/api/gdelt/alerts` n'est pas utilisée). Texte d'origine : non affichées. La route a un repli en direct et une table de gravité (`severity_map`) dont je ne sais pas ce qu'elle publie réellement : à brancher sur un **relevé réel** (`curl -s https://geopolanalytics.fr/flux-strategiques/api/gdelt/alerts` et `…/api/cache/freshness`).
- **Source des événements Oracle (non corrigée, à décider)** : (1) la « confiance » des anomalies radio est une constante par niveau (0,80 / 0,65 / 0,50, × 1,1 si confirmée, conservée au maximum par `upsert_event`) ; (2) `upsert_event` met à jour `signals` mais pas le libellé. Les corriger touche le moteur Oracle (`persistence_score` = confiance × 2^(−âge/demi-vie), `summary.avg_confidence`, graphe OMEGA, fusion) : il faut d'abord lire tous les consommateurs. Le dashboard est honnête en attendant (niveau et rapport affichés, pas de pourcentage) ; `avg_confidence` du résumé (0,751 le 26/10) n'est pas affiché : il moyenne ces constantes.
- Autres lectures de Fear & Greed avec valeur par défaut dans `investo_meter/service.py` (autour des lignes 4314 et 4336) et ailleurs : non relues.

### Non vérifié

- Aucune API de production appelée ; réponses simulées, sauf les deux **relevés réels** de fixtures (un instantané, pas une statistique).
- La zone et le rayon sont ceux du SDR : le rayon est une dispersion géométrique des intersections de cercles (`_triangulate_from_stations`), pas une erreur calibrée ; le dashboard ne la juge pas.
- Chromium seulement ; trois largeurs ; écrans étroits et tactiles non vérifiés ; 40 nouvelles clés i18n, ES/RU/ZH de moi, à faire relire.
- Les contrôles navigateur ne sont pas dans la CI (Playwright, Jinja, jsdelivr).

## 13. Mini-courbes de l'onglet Marchés (26 octobre)

**Source.** L'historique ne vient pas du dashboard et n'est pas demandé en direct à yFinance : il est lu dans l'**archive de prix
quotidiens** du système (`Flask/modules/archive/prices.py`, source `prices:yfinance`, lue par `series_archive`). Aucun cache dédié n'a
été créé : l'archive existe, est alimentée par une tâche planifiée, et porte déjà le drapeau `partial` pour la séance du jour.

**Route.** `GET /economic/api/markets/sparklines?symbols=A,B,…&sessions=20` (20 symboles au plus, 2 à 250 séances). Une réponse par
symbole : `{points: [{d, c, partial}], n, last_day, partial_last, change_pct}` ou `null` quand moins de deux séances sont archivées.
Seule la clôture brute (`close`) est lue. Une archive injoignable répond **503** `{success: false, error}`, jamais une série vide ; la
réponse en succès est mise en cache 5 minutes, pas l'échec.

**Affichage.** Une colonne « TENDANCE » : courbe de 84 × 20 px, verte si la dernière clôture dépasse la première, rouge sinon, grise
si égales ; l'info-bulle donne le nombre de séances, la variation sur la période et les dates extrêmes. La séance du jour, quand
elle est provisoire, est signalée par un **point d'arrivée creux**. Symbole non archivé : « n/d » (info-bulle « Historique non
archivé »). Archive indisponible, ou symbole absent de la réponse : cellule **vide** (ni courbe, ni valeur par défaut).

**Preuves.** `Flask/modules/economic/tests/test_sparklines.py` (12 tests, archive en mémoire ; yFinance remplacé par une fonction qui
lève, ce qui prouve qu'aucun appel direct n'a lieu) ; `market_pulse.test.js` (7 tests de géométrie) ;
`dashboard_console.check.js` étendu (courbe haussière pleine, baissière avec point creux, `null` → n/d, symbole absent → vide,
archive en échec → cellules vides et cours conservés, un seul appel groupé par secteur). **Mutation** : remplacer « n/d » par « 0 »
et le point creux par un point plein fait échouer le contrôle.

**Non vérifié.**
- Aucune archive réelle lue : les tests utilisent une archive en mémoire et des réponses simulées. Contrôle sur le serveur :
  `curl -s 'https://geopolanalytics.fr/economic/api/markets/sparklines?symbols=^GSPC,^FCHI,NVDA&sessions=20'` (un symbole absent de
  l'univers archivé doit sortir en `null`).
- L'univers archivé ne contenait pas 27 symboles des onglets sectoriels : 5 ETF (XAR, PPA, VGT, IBB, MOO) puis 22 actions individuelles
  (XOM, TTE, BP, SLB, NEM, AA, ADM, BG, DE, LMT, RTX, NOC, BA, LHX, AAPL, MSFT, AMD, JNJ, PFE, UNH, ABBV, MRK), tous ajoutés à l'archive.
  Le budget `yfinance` du gouverneur est de 2 000 appels par jour (plafond que le système s'est fixé) et le passage dépense un jeton par
  actif : 154 actifs, soit au plus 8 % du budget si ce passage quotidien en était le seul consommateur. **Débit** : le passage espace ses appels de `60 / MAX_CALLS_PER_MINUTE` secondes (1 s ;
  0,4 s avant, soit jusqu'à 150 appels par minute) ; `MAX_CALLS_PER_MINUTE = 60` est un plafond prudent de ma part, à ajuster. Le
  test `test_dashboard_sector_universe.py` fait échouer toute action ajoutée aux onglets sans être archivée. Les symboles nouvellement
  ajoutés n'ont de courbe qu'après le premier rattrapage (`period='max'`) de la tâche d'archive.
- Le 503 réel n'est pas simulé dans le contrôle navigateur (la réponse simulée est un 200 portant `success: false`) ; le test Python
  couvre le code 503, le contrôle navigateur couvre le comportement du client.
- Les clés i18n ES/RU/ZH sont de moi, à faire relire.

## 14. Alertes des flux dans l'onglet Flux (26 octobre)

**Source.** Les alertes viennent de la table du générateur, `GET /flux-strategiques/api/alerts?hours=168&limit=50`, pas de
`/api/gdelt/alerts` : cette dernière lit un cache Redis par matériau, renvoie `success: true` avec une liste vide quand le cache est
vide (relevé de l'auteur du 25/10 : `alerts: []`, `cache_hits: 6`), et ses gravités sont reconstruites d'un ton absent. Le relevé réel
de `/api/alerts?hours=168` du 25/10 comptait 50 alertes (45 RSS, 5 « synthèse » GDELT, dont les cinq défauts de l'addendum 40).

**État du générateur.** `GET /flux-strategiques/api/alerts/status` (`last_run`, `age_hours`, `stale`) est lu avec la liste, et
affiché au-dessus d'elle : dernier passage et son âge ; « en retard » ou « en échec » ; « sources muettes » (`unavailable`) ; nombre
de matériaux dont GDELT n'a donné aucun score mesuré (`stats.gdelt_skipped`). Sans passage enregistré : « aucun passage
enregistré » en orange. Un vide n'est donc jamais présenté comme une situation saine quand le générateur n'a pas tourné.

**Affichage.** Colonne de gauche : gravité (critique / élevée ; autre ou absente : n/d), matériau, source (RSS, GDELT, GDELT Σ, PRIX,
RISQUE), titre, score de la source (n/d si absent ; un 0 reste 0), âge ; la description en info-bulle. Colonne de droite : stress
composite puis matériaux, inchangés. L'âge se lit sur `created_at` : une heure illisible donne « n/d », jamais un âge calculé.

**Dépendances de déploiement.**
1. L'heure de création en UTC (PR #151) **et sa migration**, faites sur le serveur le 26/10 (déploiement `42949d6`, 600 alertes converties) :
   `created_at` arrive au navigateur en ISO 8601 suffixé `Z`. Avant, c'était l'heure locale étiquetée « GMT », illisible (« n/d » honnête).
2. Le score GDELT corrigé (PR #152, fusionnée) : sans lui, les cinq synthèses « critiques à 70/100 » s'affichent (avec lui, `get_alerts`
   ne les sert plus). À vérifier sur le serveur : `curl -s 'https://geopolanalytics.fr/flux-strategiques/api/alerts?hours=168' | python3 -c "import sys,json; print([a['id'] for a in json.load(sys.stdin)['alerts'] if a['source']=='GDELT_SYNTHESIS'])"` doit afficher `[]` (les lignes restent en base).

**Preuves.** `dashboard_console.check.js` étendu (Chromium, vraie page, 1366 / 1920 / 2560 px) : quatre alertes dont une sans
score, une sans gravité, une à l'heure « GMT » illisible ; état du générateur (muettes, GDELT sans score) ; générateur sans passage ;
la **mutation** (score absent affiché 0, bandeau « sans passage » sans alerte) fait échouer le contrôle.

**Non vérifié.** Aucune API de production : réponses simulées à la forme du relevé du 25/10 ; l'état réel du générateur n'a été vu
que dans la sortie collée par l'auteur (`stale` tronqué). Pas de test de tri : l'ordre est celui du serveur (plus récente d'abord).
Clés i18n ES/RU/ZH de moi, à faire relire.

