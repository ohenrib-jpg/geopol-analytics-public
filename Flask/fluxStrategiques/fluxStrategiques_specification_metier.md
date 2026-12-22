# Spécification métier - Module FluxStrategiques

## Contexte
Le module FluxStrategiques est un outil d'analyse des risques d'approvisionnement en matières stratégiques (terres rares, semi-conducteurs) pour décideurs géopolitiques.

## Questions métier centrales

### 1. Quel est le niveau de risque stratégique d'un matériau donné ?
**Réponse** : Un score composite (0-100) calculé à partir de 5 indicateurs :
- **Concentration d'approvisionnement** (HHI) : dépendance à un nombre limité de pays producteurs
- **Risque géopolitique** (GDELT) : tensions politiques dans les régions productrices
- **Volatilité des prix** : instabilité des marchés financiers
- **Dépendance commerciale** : expositions aux chaînes d'approvisionnement
- **Facteurs régionaux** : politiques commerciales, restrictions à l'exportation

**Échelle de risque** :
- 0-24 : **Faible** - Approvisionnement stable, diversifié, peu de tensions
- 25-49 : **Modéré** - Quelques points de vigilance, surveillance recommandée
- 50-74 : **Élevé** - Dépendances critiques, tensions géopolitiques actives
- 75-100 : **Critique** - Risque systémique, nécessite actions immédiates

### 2. Pourquoi ce risque est-il élevé / modéré / faible ?
**Réponse** : Le frontend doit montrer la décomposition du risque :
- Contribution de chaque indicateur au score total
- Événements géopolitiques récents (GDELT) ayant impacté le score
- Données de concentration (parts de marché des producteurs)
- Tendances des prix (volatilité historique)
- Dépendances commerciales (flux d'import/export)

**Exemple** : "Le néodyme est à risque élevé (68/100) en raison de :
  - Concentration extrême (Chine : 70% de la production mondiale)
  - 3 alertes géopolitiques récentes dans la région productrice
  - Volatilité des prix en hausse de 15% sur le trimestre
  - Dépendance européenne à 90% aux importations chinoises"

### 3. Quelles régions ou pays concentrent le risque ?
**Réponse** : Cartographie des :
- **Pays producteurs** avec leur part de marché et score de risque local
- **Flux commerciaux** principaux (exportateurs → importateurs)
- **Zones de tension** géopolitique (événements GDELT géolocalisés)
- **Régions dépendantes** (UE27, USA, Japon, etc.)

**Visualisation** : Carte interactive avec couches :
1. Producteurs (taille = part de marché, couleur = risque)
2. Flux commerciaux (épaisseur = volume, couleur = risque)
3. Alertes GDELT (icônes par type d'événement)

### 4. Quels signaux récents (GDELT) indiquent une dégradation ?
**Réponse** : Liste chronologique des événements GDELT des dernières 72h :
- **Type d'événement** : Manifestation, Conflit, Sanction, Accord, etc.
- **Localisation** : Pays, région, coordonnées
- **Sévérité** : Score CAMEO (0-10)
- **Impact estimé** sur l'approvisionnement (faible/moyen/élevé)
- **Source** : lien vers l'article GDELT original

**Filtres** :
- Par matériau (événements liés aux pays producteurs)
- Par région (Asie, Europe, Amériques, etc.)
- Par type (seulement les événements à haut impact)
- Par période (24h, 72h, 7 jours)

### 5. Comment comparer deux matériaux ou deux régions ?
**Réponse** : Tableau comparatif côte à côte avec :
- **Scores globaux** et catégories de risque
- **Décomposition par indicateur** (graphiques en barres)
- **Points forts/faibles** de chaque matériau
- **Recommandations différenciées** par matériau
- **Projection** à 6 mois (tendances actuelles)

**Cas d'usage** :
- "Comparer le néodyme et le dysprosium pour prioriser les actions"
- "Comparer la dépendance UE27 vs USA sur le gallium"
- "Identifier quel matériau nécessite une diversification urgente"

## Les 4 vues du frontend

### Vue 1 : Matériau (prioritaire)
**Objectif** : Répondre aux questions 1, 2 et 3 pour un matériau spécifique.

**Contenu** :
1. **Identité** : Code, nom, catégorie, applications stratégiques
2. **Score de risque** : Jauge avec couleur, label, score numérique
3. **Décomposition** : 5 indicateurs avec contribution au score
4. **Producteurs** : Top 5 pays avec parts de marché et risques associés
5. **Alertes récentes** : Liste des 5 dernières alertes GDELT
6. **Tendances** : Évolution du score sur 30 jours (si données disponibles)
7. **Sources** : Liste explicite des sources de données utilisées

### Vue 2 : Alertes stratégiques
**Objectif** : Répondre à la question 4.

**Contenu** :
1. **Filtres** : Matériau, région, type, période, sévérité
2. **Liste chronologique** : Événements avec icônes, localisation, impact
3. **Carte des alertes** : Visualisation géographique
4. **Statistiques** : Nombre d'alertes par type, région, tendance temporelle
5. **Alertes critiques** : Mise en avant des événements à haut impact

### Vue 3 : Comparaison
**Objectif** : Répondre à la question 5.

**Contenu** :
1. **Sélection** : Choix de 2-3 matériaux maximum
2. **Tableau comparatif** : Scores côte à côte
3. **Graphiques radars** : Comparaison des indicateurs
4. **Recommandations** : Actions prioritaires par matériau
5. **Scénarios** : "Que se passe-t-il si le principal producteur cesse ses exportations ?"

### Vue 4 : Carte (optionnelle)
**Objectif** : Visualiser spatialement les risques (question 3).

**Contenu** :
1. **Carte Leaflet/OpenStreetMap** avec couches activables
2. **Producteurs** : Points avec popups détaillés
3. **Flux commerciaux** : Arcs entre pays
4. **Alertes GDELT** : Marqueurs d'événements
5. **Régions dépendantes** : Surbrillance des importateurs majeurs

## Principes d'affichage

### Clarté avant exhaustivité
- **1 écran = 1 question métier** : Pas de surcharge cognitive
- **Hiérarchie visuelle** : Élément principal en haut à gauche, détails progressifs
- **Langage naturel** : Phrases complètes, pas de codes techniques
- **Explicitation des sources** : "Donnée provenant de GDELT du 2026-01-01"

### Backend calcule, frontend expose
- **Tous les calculs** effectués par le backend
- **Tous les formats** (couleurs, labels, unités) fournis par le backend
- **Frontend** se limite à l'affichage, la navigation, l'interaction utilisateur
- **État** : Le frontend garde l'état de navigation, pas l'état métier

### Interface d'analyse stratégique
- **Design sobre** : palette "Mission Control" (bleu foncé, vert, orange, rouge)
- **Typographie lisible** : polices sans-serif, tailles adaptées
- **Espacement généreux** : aération pour faciliter la lecture
- **Responsive** : utilisable sur tablette et desktop

## Routes backend associées (par vue)

### Vue Matériau
- `GET /materials/<CODE>` : identité du matériau
- `GET /materials/<CODE>/risk` : score et décomposition
- `GET /gdelt/<CODE>` : données GDELT agrégées
- `GET /gdelt/alerts/<CODE>` : alertes récentes
- `GET /indicators/hhi/<CODE>` : concentration HHI

### Vue Alertes
- `GET /gdelt/alerts/<CODE>` (avec filtres optionnels)
- `GET /gdelt/geo/<CODE>` : données géolocalisées (si disponible)

### Vue Comparaison
- `GET /compare?materials=CODE1,CODE2` (nouvelle route)
- `POST /compare` (maintenu pour compatibilité)

### Vue Carte
- `GET /materials/<CODE>/producers` : producteurs géolocalisés (à créer)
- `GET /gdelt/geo/<CODE>` : alertes géolocalisées

---
*Document de spécification métier - v1.0 - 2026-01-02*

**Prochaines étapes** :
1. Validation de cette spécification par les parties prenantes
2. Définition détaillée des wireframes (Étape 2)
3. Conception de l'architecture frontend (Étape 3)