# Vérification de l'audit `THEORY.md` contre le code — 12/12/2026

**Objet :** confronter l'audit du module « Théorie des jeux » (document `THEORY.md`, audit Cline) au code de `main`
(commit `62ae81b`, fusion de la PR #258), et relever ce que l'audit n'a pas vu.

**Méthode :** lecture de `solver.py`, `scenarios/*.py`, `projector.py`, `dempster_shafer.py` (en partie), du pont Oracle,
des consommateurs du Trade-Bot et du panneau du Quant-Lab ; exécution des tests existants ; essais numériques hors
ligne (Python 3.11, `requirements-ci.txt`). Les scripts d'essai ne sont pas dans le dépôt (voir §5 pour les reproduire).

---

## 1. Résumé

L'audit voit juste sur l'**interface** (matrices jamais montrées, alpha figé, polices trop petites), mais il est en
partie **dépassé** (les dépendances sont épinglées, des routes existent, la couverture des sources est déjà affichée),
et surtout il **passe à côté de défauts de fond** qui touchent ce que le module publie et transmet au Trade-Bot :

| # | Constat | Gravité |
|---|---------|---------|
| C1 | Le solveur de Nash renvoie de **faux équilibres** ; 4 scénarios sur 5 publient un équilibre principal faux | Critique |
| C2 | Le signal Delta compare l'équilibre à des distributions **« observées » écrites en dur** quand les données manquent | Critique |
| C3 | Une **ignorance totale** (Pl = 1) est publiée comme « escalade probable, risque élevé » | Critique |
| C4 | Le scénario générique (scénarios personnalisés) publie un **intervalle robuste inventé** et des masses DS constantes | Élevée |
| C5 | Le solveur remplace un échec par **valeur 0,0 et stratégies uniformes** | Moyenne |
| C6 | **Aucun test** ne vérifie le solveur, le minimax robuste, le Delta ni `observe_behavior` | Élevée |

C1 à C3 enfreignent les règles 1, 3, 5 et 8 de `REGLES_DU_PROJET.md` (« vérité des données »), et leurs sorties
(`delta_signals`, `overall_risk`, `row_dominant_strategy`, `game_value`) sont lues par le Trade-Bot et l'Oracle.

---

## 2. Constats critiques absents de l'audit

### C1 — Le solveur de Nash renvoie de faux équilibres

**Cause** (`solver.py`, `_solve_support`) :
- quand les supports n'ont pas la même taille, le système d'indifférence n'est pas carré et il est résolu par
  moindres carrés (`np.linalg.lstsq`, lignes 259 et 290) : la solution approchée est acceptée sans vérifier qu'elle
  satisfait les équations ;
- la vérification finale (lignes 312-324) compare les stratégies **hors** support à la **moyenne** des gains dans le
  support, mais ne vérifie jamais que les stratégies **du** support donnent le même gain. Un joueur peut donc
  préférer strictement une stratégie de son support : ce n'est pas un équilibre.

**Preuves** (critère : aucune stratégie pure ne rapporte plus que la stratégie mixte jouée) :

| Jeu | Attendu | Renvoyé par `nash()` |
|-----|---------|----------------------|
| Dilemme du prisonnier `A=[[3,0],[5,1]]`, `B=Aᵀ` | 1 équilibre (D, D) | 3 équilibres ; principal : ligne D, colonne (0,5 ; 0,5) — **faux** |
| Poule mouillée `A=[[0,-1],[1,-10]]`, `B=Aᵀ` | 3 équilibres | 5 équilibres, dont 2 faux |
| 400 jeux aléatoires 2×2 à 4×4 | — | 4 337 équilibres renvoyés, **3 431 faux** (79 %) |
| Pierre-feuille-ciseaux (minimax) | valeur 0, uniforme | correct |

**Sur les scénarios réels** (matrices construites avec `data = {}`) :

| Scénario | Équilibres annoncés | Vrais | Équilibre principal publié | Vrai équilibre |
|----------|--------------------:|------:|----------------------------|----------------|
| Ormuz | 14 | 1 | correct | (3ᵉ ; 3ᵉ) |
| Mer Rouge | 12 | 1 | **faux** : Houthis (0 ; 0,5 ; 0,5 ; 0) | Houthis 3ᵉ stratégie pure |
| Taïwan | 12 | 1 | **faux** : US/Taïwan (0,5 ; 0 ; 0,5 ; 0) | US/Taïwan `show_of_force` pur |
| Cachemire | 11 | 1 | **faux** : Pakistan (0,5 ; 0,5 ; 0 ; 0), Inde 2ᵉ | Pakistan 2ᵉ, Inde 3ᵉ |
| Levier chinois | 10 | 1 | **faux** : Chine (⅓ ; ⅓ ; ⅓ ; 0), coalition 2ᵉ | Chine 3ᵉ, coalition 4ᵉ |

La règle de sélection (« l'équilibre de plus forte somme des gains », `solver.py:197-204`, décrite dans
`methodology.html` §5.3) choisit ici parmi des candidats majoritairement faux. Le compteur `n_equilibria` publié
(10 à 14) est lui aussi faux : chaque matrice testée n'a qu'un seul équilibre.

**Limite de l'essai :** les matrices de production dépendent des données vivantes (modificateurs) ; l'essai porte sur
les matrices nominales. Le défaut est structurel : il touche toute matrice.

**Correction proposée :** vérifier, pour chaque candidat, la condition d'équilibre complète (gain de chaque stratégie
pure ≤ gain du mixte, à tolérance près) ; ne résoudre que des supports de même taille par système carré, ou contrôler
le résidu ; à défaut, utiliser une bibliothèque éprouvée (`nashpy`, à essayer avant de l'ajouter, règle « outils
existants » 2). Tests de référence : dilemme du prisonnier, poule mouillée, chasse au cerf, pierre-feuille-ciseaux,
et jeux aléatoires vérifiés par le critère ci-dessus — ils échouent aujourd'hui.

### C2 — Le Delta compare l'équilibre à des distributions « observées » inventées

Dans les cinq scénarios, `observe_behavior` part d'une distribution écrite en dur (« default: grey zone dominant »,
`taiwan.py` ; « default: mostly status_quo », `ormuz.py` ; etc.) et remplace chaque entrée absente par 0
(`data.get(...) or 0`). Sans aucune donnée :

| Scénario | Couverture | Delta publié | Projection court terme |
|----------|-----------:|--------------|------------------------|
| Ormuz | 0 % | Iran 0,69 ; coalition 0,65 | `DEVIATION`, risque **high** |
| Mer Rouge | 0 % | Houthis 0,42 ; coalition 0,58 | `DEVIATION`, **elevated** |
| Taïwan | 0 % | Chine 0,52 ; US/Taïwan 0,42 | `DEVIATION`, **high** |
| Cachemire | 0 % | Pakistan 0,29 ; Inde 0,58 | `ESCALATION_PROBABLE`, **high** (C3) |
| Levier chinois | 0 % | Chine 0,25 ; coalition 0,55 | `ESCALATION_PROBABLE`, **high** (C3) |

Ces Delta mesurent l'écart entre un équilibre (souvent faux, C1) et une constante : ce n'est pas un signal.

**Où ils vont :**
- `projector.get_summary` → clé Redis `game_theory:{scénario}:latest` ;
- `tradebot/decision_framework.py:295-299` : tout Delta > 0,15 rend l'acteur « déviant » (`deviating_actors`) ;
- `tradebot/algo_decider.py:329-358` : plus d'un acteur déviant → Nash « instable » ;
- `oracle/game_theory_bridge.py:60-66` → `nash_deviation_max` → `oracle/fusion_engine.py:259` (`gt_correction`) ;
- le contexte LLM (`projector._format_llm_single`) écrit « ALERT: … DEVIATES from Nash » au-delà de 0,2.

`methodology.html` (« observed behavior (inferred from live intelligence) ») ne dit pas vrai quand l'entrée manque
(règle 5).

**Correction proposée :** une observation absente reste absente (`None`, avec provenance) ; le Delta d'un acteur
sans observation est `None` ; aucune projection `DEVIATION` sans observation mesurée. Ce changement modifie les
entrées des deux moteurs du Trade-Bot : il doit être daté, consigné dans l'archive des observations et s'appliquer
aux deux moteurs de la même façon (règle « Compte rendu » 3), avec une ligne au Journal des méthodes (§08).

### C3 — Une ignorance totale est publiée comme risque élevé

Avec zéro preuve, la masse est entièrement sur Θ : Bel = 0, Pl = 1, ignorance = 1. Les projections testent
`p_escalation = plausibility > 0.5` et publient « Evidence supports escalation (Pl=1.00) », risque `high`
(Cachemire, levier chinois, et les autres scénarios dès que le Delta inventé passe sous 0,3). `get_summary` en tire
`overall_risk = 'high'`, lu par le Trade-Bot. La plausibilité seule ne prouve rien : c'est la croyance (Bel) qui
porte la preuve, la largeur Pl − Bel est de l'ignorance (règle 7).

**Correction proposée :** fonder les niveaux de risque sur Bel (et publier [Bel, Pl]) ; sous une ignorance
dominante, publier « indéterminé », jamais un niveau de risque.

### C4 — Scénario générique (scénarios personnalisés)

`scenarios/generic.py` :
- ligne 119 : `robust_minimax(A, margin=ign * 2)` lève `TypeError` (le paramètre `margin` n'existe pas) ; l'exception
  est avalée et l'intervalle publié est **(valeur − 1, valeur + 1)**, inventé ;
- lignes 57-68 : masses DS constantes (0,1 ; 0,2 ; 0,7) publiées comme croyance et plausibilité ;
- lignes 47-55 : observation uniforme inventée, d'où un Delta sans objet ;
- lignes 84-89 : en cas d'erreur, valeur 0,0 et stratégies uniformes.

Essai (dilemme du prisonnier en scénario personnalisé) : valeur publiée 3,0 (équilibre faux, C1), intervalle (2,0 ;
4,0), Bel 0,1, Pl 0,8, Delta 0,46.

### C5 — Replis chiffrés dans le solveur

`minimax` (lignes 103-109) et `nash` (lignes 188-195) renvoient valeur 0,0 et stratégies uniformes en cas d'échec,
avec l'erreur cachée dans `metadata`. Aucun appelant ne lit cette erreur. Essai : 0 échec du programme linéaire sur
2 000 matrices aléatoires, donc le repli ne se déclenche presque jamais, mais il enfreint les règles 1 et 4.

### C6 — Les tests ne vérifient pas le cœur mathématique

Les tests passent (349 réussis : 322 dans `game_theory/tests`, 27 dans `economic/tests/test_game_theory_routes.py`),
mais aucun n'appelle `GameSolver`, `nash`, `robust_minimax`, `compute_delta` ni `observe_behavior`. Ils couvrent la
provenance, les conseils aux voyageurs, les alliances, la posture navale, le catalogue. C'est ce qui a laissé C1 et
C2 passer.

**Autre observation :** la suite a pris 18 minutes, et chaque instanciation de scénario environ 55 s hors ligne ;
cause non identifiée (probablement des connexions réseau ou Redis qui attendent leur délai).

---

## 3. Vérification point par point de l'audit

| Affirmation de l'audit | Verdict | Preuve |
|------------------------|---------|--------|
| Le module compte 38 fichiers | **Faux** | 43 fichiers ; `economic_coupling.py` (613 lignes) absent de l'inventaire |
| `sys.path.insert` dans les scénarios | **Confirmé** (4 sur 6) | `taiwan.py:37`, `red_sea.py:41`, `kashmir.py:38`, `ormuz.py:39` ; inutile car les imports sont déjà absolus (`Flask.modules…`) |
| `np.random.uniform` sans graine | **Confirmé, mais secondaire** | `solver.py:99`, seulement dans un repli qui ne s'est jamais déclenché (0 sur 2 000). Le calcul est déjà déterministe à entrée égale ; la reproductibilité dépend des **entrées vivantes**, pas de la graine |
| Alpha de Hurwicz figé à 0,5 | **Confirmé** | les 5 scénarios appellent `robust_minimax(..., alpha=0.5)` |
| Dépendances à épingler | **Dépassé** | `requirements.txt` : `numpy==1.26.2`, `scipy>=1.13.0` (seul scipy n'est pas figé) |
| Endpoints REST à créer | **En partie dépassé** | routes existantes sous `/economic/api/macro/quant/game-theory` : vue d'ensemble, `/scenarios`, `/conflicts`, `/alliances`, `/coupling`, `/conditionals` (GET/POST) et scénarios personnalisés. Il faut les étendre, pas en créer d'autres (règle « outils existants » 1) |
| Matrices de gains jamais affichées | **Confirmé** | `get_summary` ne publie pas les matrices |
| Équilibres de Nash illisibles | **En partie dépassé** | la distribution complète `equilibrium_strategies` est publiée et lue (`quant-lab.js:2915`) ; rendu visuel non vérifié |
| Qualité des données cachée | **Faux** | `data_coverage`, `missing_sources`, `unmeasured_inputs` publiés et affichés (`quant-lab.js:3038-3050`) ; `input_provenance` et `evidence_status` publiés mais non affichés |
| Polices 8-9 px | **Confirmé** | ex. `font-size:9px`, `quant-lab.js:3045` |
| Pas de tests par scénario | **En partie faux** | des tests existent (levier chinois, provenance, posture navale…), mais aucun sur le solveur ni le Delta (C6) |
| Critère « scénario 2×4 » | **Faux** | les 5 scénarios sont des jeux 4×4 ; `nash()` : 0,01 s en 4×4, 3,5 s en 8×8 |

**Points que j'avais soulevés à la lecture de l'audit, vérifiés ici :**

| Point | Verdict |
|-------|---------|
| Limite de taille des jeux | **Existe** pour les scénarios personnalisés : `validation.py:22`, `MAX_STRATEGIES = 8` (8×8 : 3,5 s par calcul). Mon inquiétude d'un blocage du serveur était exagérée |
| Somme nulle ou non | Le minimax robuste est appliqué à `(A − B) / 2`, la composante à somme nulle du jeu, et non au jeu lui-même. `robust_interval` n'est donc **pas** un intervalle autour de `game_value` (valeur de Nash), alors que les deux sont publiés côte à côte. C'est commenté dans `ormuz.py:423-424` seulement ; à documenter |
| Sélection d'équilibre | Règle explicite et documentée (plus forte somme des gains), mais elle s'applique à des candidats faux (C1) |
| Conflit de Dempster | Règle de Dempster normalisée ; conflit total → ignorance totale ; conflit moyen par paire intégré à la confiance. Pas de seuil d'alerte sur K |

---

## 4. Ce qui n'a pas été vérifié

- Les **valeurs réelles en production** : tous les essais sont hors ligne, avec `data = {}` ou des matrices de test.
  Avec les données vivantes, les matrices changent (modificateurs) et les Delta aussi ; C1 et C2 restent structurels.
- Le rendu visuel du Quant-Lab et de l'Oracle (aucune capture faite).
- `data_bridge.py`, `actors.py`, `economic_coupling.py`, `conflicts.py` et les connecteurs (non relus en détail).
- Le reste de `methodology.html` §5.3 au-delà des passages cités.
- La cause de la lenteur des tests (18 min).

## 5. Commandes de contrôle

Rejouer, sur le serveur, la validité des équilibres publiés avec les données vivantes :

```bash
cd /chemin/vers/geopol-analytics && python3 - <<'EOF'
import numpy as np
from Flask.modules.game_theory.projector import StrategicProjector, SCENARIO_REGISTRY
P = StrategicProjector()
for sid, reg in SCENARIO_REGISTRY.items():
    sc = P._get_scenario(sid)
    data = getattr(P.data_bridge, reg['data_collector'])()
    A, B = sc.build_payoff_matrix(data)
    r = sc.solver.nash(A, B)
    ok = lambda p, q: (A @ q).max() <= p @ A @ q + 1e-6 and (B.T @ p).max() <= p @ B @ q + 1e-6
    print(sid, 'principal vrai :', ok(r.strategy_row, r.strategy_col),
          '| vrais / annoncés :', sum(ok(np.array(p), np.array(q)) for p, q in r.equilibria), '/', len(r.equilibria),
          '| couverture :', sc.data_quality(data)['data_coverage'])
EOF
```

---

## 6. Priorités proposées

| Lot | Contenu | Remarque |
|-----|---------|----------|
| **0 — Correction** | C1 (solveur et tests de référence, qui échouent d'abord) ; C2 (observation absente → Delta `None`) ; C3 (risque fondé sur Bel, « indéterminé » sous ignorance) | Change les entrées du Trade-Bot : daté, consigné, appliqué aux deux moteurs ; Journal des méthodes |
| **1 — Assainissement** | C4 (scénario générique), C5 (échec explicite du solveur), suppression des `sys.path.insert`, documentation de `(A − B) / 2` | Faible risque |
| **2 — Interface (audit)** | Publier les matrices, curseur alpha (paramètre dans la route existante), afficher `input_provenance`, polices et contrastes | Reprend les bonnes idées de l'audit |
| **3 — Pédagogie et recherche** | Bac à sable de jeux classiques (servant aussi de tests), export CSV/LaTeX avec instantané des entrées | Après le lot 0 : exporter des équilibres faux n'aurait aucun sens |

---

## 7. Corrections apportées (même jour)

Lots 0 et 1 réalisés ; détail et bascule dans l'addendum 146 de `Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md`,
ligne au Journal des méthodes (§08) et §5.3 réécrit dans `templates/methodology.html`.

| Constat | Correction | Fichiers |
|---------|-----------|----------|
| C1 | Condition de Nash complète sur chaque candidat (`GameSolver.is_equilibrium`), résidu des moindres carrés contrôlé | `solver.py` |
| C5 | Échec du programme linéaire ou aucun équilibre : valeur et stratégies `None`, raison publiée (`equilibrium_error`) ; plus de perturbation aléatoire ; `alpha` validé dans [0, 1] ; `ValueError` au lieu d'`assert` | `solver.py` |
| C2 | `OBSERVATION_INPUTS` par acteur ; `behavior_observation` et `delta_signals` dans la classe de base ; plus aucun `or 0` dans `observe_behavior` ; `observed_behavior` publié (stratégie estimée ou entrées manquantes) | `scenarios/*.py`, `projector.py` |
| C3 | `short_term_projection` (milieu de [Bel, Pl], « undetermined » si Pl − Bel ≥ 0,5), `monitoring_projection` (« low » seulement sur entrée mesurée), `overall_risk` « undetermined » sans niveau lu | `scenarios/base.py`, `projector.py` |
| C4 | Scénario générique : ignorance totale, chaîne commune, aucune observation | `scenarios/generic.py` |
| C7 | Confiance DS = (1 − ignorance) × (1 − 0,3 × conflit) | `dempster_shafer.py` |
| Consommateurs | Oracle (scénario indéterminé écarté avec sa raison), agrégat Celery (`None` au lieu de 0,0 / « low »), dossier du Trade-Bot (risque indéterminé non classé), instantané des données, contexte LLM, Quant-Lab (« NON OBSERVÉ », « indéterminé », « -- ») | `oracle/game_theory_bridge.py`, `tasks/scheduled_tasks.py`, `tradebot/decision_framework.py`, `services/data_snapshot.py`, `static/economic/quant-lab.js` |
| Nettoyage | `sys.path.insert` retirés des 4 scénarios ; composante à somme nulle documentée | `scenarios/*.py` |

**Tests.** `tests/test_solver.py` (16) et `tests/test_observation_honesty.py` (28). Sur l'ancien code : 43 échecs sur 44.
Une partie de ces échecs vient d'une fonction absente de l'ancien code (`is_equilibrium`, `observed_behavior`) plutôt que
du défaut lui-même ; les faux équilibres de l'ancien solveur sont établis indépendamment par les essais du § 2.

**Après correction, sans aucune donnée :** un seul équilibre par scénario, et c'est le vrai ; Delta `None` partout ;
risque « undetermined » partout.

**Hors de ce lot :** lots 2 et 3 (publication des matrices, curseur alpha, export, bac à sable pédagogique).

---

## 8. Lots 2 et 3 réalisés (même jour)

| Élément de l'audit | Réalisation | Fichiers |
|--------------------|-------------|----------|
| Matrices de gains visibles | Chaque résultat publie `game` : matrices courantes des deux acteurs, tous les équilibres trouvés, intervalles de la composante à somme nulle. Quant-Lab : table colorée, support des équilibres en gras, équilibre principal marqué ★, libellés lisibles sans la couleur | `scenarios/base.py` (`game_publication`), `projector.py`, `quant-lab.js`, `quant_lab.html` |
| Curseur alpha de Hurwicz | Sensibilité du minimax robuste calculée avec le résultat (α de 0 à 1, pas de 0,1) ; le curseur ne relance aucun calcul. α publié reste 0,5 | idem |
| Qualité des données | Table de provenance (statut, source, âge de chaque entrée) et comportement observé de chaque acteur ou entrées manquantes | `quant-lab.js` |
| Export CSV / LaTeX | `GET …/quant/game-theory/export?scenario=…&format=json|csv|latex` : dernier résultat publié, en-tête de reproductibilité (heures, version du code déployé ou « inconnue », SHA-256, couverture), valeurs absentes écrites « absent » ; aucune donnée brute de fournisseur | `export.py`, `routes_macro.py` |
| Bac à sable pédagogique | `GET …/sandbox/presets`, `POST …/sandbox` : 7 jeux classiques sourcés et saisie libre (2 à 6 stratégies) ; équilibres, meilleures réponses, Pareto, dominance itérée, niveaux de sécurité, valeur minimax d'un jeu à somme nulle ; 30 calculs par minute et par adresse, rien d'enregistré | `sandbox.py`, `routes_macro.py` |
| Glossaire et références | Bloc dépliable sous les panneaux, renvoi à la méthodologie § 5.3 | `quant_lab.html` |
| Accessibilité | Polices des panneaux de théorie des jeux portées de 7-10 px à 10-12 px ; tables avec en-têtes `scope`, étiquettes ARIA des cases et des champs, curseur étiqueté, focus visible, sens jamais porté par la seule couleur | `quant_lab.html`, `quant-lab.js` |

**Tests :** `tests/test_sandbox_export.py` (19) — jeux classiques contre leurs équilibres connus, validation des saisies,
export (absent écrit « absent », échappement LaTeX, empreinte), routes (limite de débit, aucun calcul à l'export).
**Vérification visuelle :** les panneaux réels et le vrai `quant-lab.js`, alimentés par un calcul hors ligne du scénario
Taïwan, rendus dans Chromium ; aucune erreur de console. Pas de vérification sur le site réel.

**Non réalisé :** notebooks Jupyter, `CITATION.cff` (le nom de l'auteur à citer est à fournir), test SUS auprès
d'utilisateurs, matrice éditable sur les scénarios réels (le bac à sable en tient lieu, sans toucher aux scénarios qui
nourrissent le Trade-Bot).

## 9. Constat en chemin : le couplage économique repose sur des constantes (C8, à arbitrer)

`economic_coupling.py` lit `comtrade:bilateral:{A}:{B}`, que rien n'écrit dans le dépôt (recherche sur tout `Flask/`).
Il retombe donc toujours sur `_default_trade_estimate` : des couplages écrits en dur, ni sourcés ni datés (États-Unis–Chine
0,75 ; Pakistan–Inde 0,08 ; paire inconnue « couplage modéré » 0,5). Ces constantes produisent un `game_modifier` ajouté
aux matrices de gains des cinq scénarios (`payoff_modifier_matrix`), publié comme `coupling_index` par la route
`/coupling` et dans les métadonnées. Règles 1 et 2 de `REGLES_DU_PROJET.md` : une valeur statique doit être sourcée et
millésimée, une absence reste absente. Le corriger change les matrices, donc les équilibres : décision de l'auteur.

**Correction de C8 (même jour, décision de l'auteur).** Sans commerce bilatéral mesuré, le couplage est absent
(`status: absent`) : aucun modificateur de gains, aucun coût d'escalade, panneau « NON MESURÉ ». La fuite des capitaux ne
compte que les valeurs refuges mesurées. Tests : `tests/test_economic_coupling.py` (5, en échec sur le code précédent).
Reste possible : une tâche qui écrirait `comtrade:bilateral` à partir de `TradeService.get_trade_flows` (non écrite, non
essayée contre l'API).

**Écrivain du cache (même jour).** Tâche hebdomadaire `geopol.game_theory.bilateral_trade` (lundi 05:53) : importations
annuelles déclarées à COMTRADE, par partenaire (séries historiques ; les données récentes ne sont pas utilisées, une
partie étant payante avec l'API V2). Niveau = moyenne géométrique des parts du partenaire dans les importations de
chacun (10 % = couplage plein) ; secteurs = année récente contre année de pic sur dix ans. Choix de l'auteur. Un pays qui
ne déclare pas laisse le couplage absent, avec sa raison. Tests : `tests/test_bilateral_trade.py` (8, connecteur
doublé) ; réponses réelles de COMTRADE non vérifiées.

**Décision de l'auteur du 13/12/2026.** Seuil d'ignorance de 0,5 confirmé (risque « undetermined » au-delà).
Le même jour, l'exigence que toutes les entrées d'un acteur soient observées est remplacée par le Delta en intervalle
(ci-dessous).

**Delta en intervalle (décision de l'auteur du 13/12/2026).** Une entrée manquante prend son domaine ; le Delta devient
[Δmin ; Δmax] et le Delta publié est Δmin (déviation seulement si certaine). Tests : `tests/test_delta_interval.py`.

## 10. Delta contre le QRE (13/12/2026)

Constat en production : Delta plancher 0,46 à 0,73 au calme, « DEVIATION » dans les cinq scénarios (Nash pur contre
tables étalées). Prédiction remplacée par le QRE logit, λ estimé sur l'état calme de référence ; Delta publié seulement
pour les scénarios calibrés (mer Rouge, Cachemire). Ormuz, Taïwan et levier chinois : gains nominaux et comportement de
référence incohérents, à revoir par l'auteur. Détail : addendum 146 de l'audit des données. Contrôle sur le serveur :
cinq équilibres principaux vrais.
