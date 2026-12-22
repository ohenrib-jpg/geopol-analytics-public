# Vues UI et wireframes textuels - Module FluxStrategiques

## Vue 1 : Matériau (page unique par matériau)

### URL
`/flux-strategiques/material/NEODYMIUM` (exemple)

### Layout
```
+-------------------------------------------------------------------------+
| [Logo GEOPOL]  Module FluxStrategiques  [Menu: Matériau|Alertes|Comparer]|
+-------------------------------------------------------------------------+
| NEODYMIUM - Terres rares                                          [EU27]|
| Score de risque: 68/100 - ÉLEVÉ (cercle couleur orange)                 |
|                                                                         |
| +-----------------+  +-----------------+  +-----------------+           |
| | Concentration   |  | Géopolitique    |  | Prix           |            |
| | HHI: 0.92       |  | Score: 75       |  | Volatilité: 45 |            |
| | (Contrib: 35%)  |  | (Contrib: 30%)  |  | (Contrib: 20%) |            |
| +-----------------+  +-----------------+  +-----------------+           |
|                                                                         |
| +-----------------+  +-----------------+                                 |
| | Dépendance      |  | Régional        |                                 |
| | commerciale: 60 |  | Facteurs: 55    |                                 |
| | (Contrib: 10%)  |  | (Contrib: 5%)   |                                 |
| +-----------------+  +-----------------+                                 |
|                                                                         |
| ## Producteurs principaux                                              |
| +---------------------------------------------------------------------+ |
| | Chine (70%) | USA (15%) | Australie (10%) | Autres (5%)              | |
| | Risque élevé| Modéré    | Faible          |                          | |
| +---------------------------------------------------------------------+ |
|                                                                         |
| ## Alertes récentes (GDELT)                                            |
| +---------------------------------------------------------------------+ |
| | [ICÔNE] 2026-01-01 - Chine: Manifestation anti-gouvernementale      | |
| |         Région: Mongolie-Intérieure, Impact: Moyen                  | |
| | [ICÔNE] 2025-12-31 - USA: Débat parlementaire sur les exportations | |
| |         Washington, Impact: Faible                                  | |
| +---------------------------------------------------------------------+ |
|                                                                         |
| ## Sources des données                                                 |
| • Concentration: World Bank Mineral Surveys 2025                        |
| • Géopolitique: GDELT API (dernières 72h)                               |
| • Prix: Alpha Vantage Commodities (NYMEX)                               |
| • Dépendance: Eurostat COMEXT 2024                                      |
| • Mise à jour: 2026-01-02 10:00 UTC                                     |
+-------------------------------------------------------------------------+
```

### Composants
1. **En-tête** : Logo, titre module, menu navigation, sélecteur de région (EU27/USA/CHN/Global)
2. **Titre matériau** : Code, nom, catégorie
3. **Jauge de risque** : Cercle/Camembert avec score numérique (0-100), couleur, label textuel
4. **Indicateurs détaillés** : 5 cartes avec score individuel, contribution au score global, tendance (↑↓)
5. **Producteurs** : Barres horizontales ou tableau avec pays, part de marché, score risque
6. **Alertes** : Liste chronologique des 5 dernières alertes GDELT avec icône type, date, localisation, impact
7. **Sources** : Liste explicite des sources avec dates/horaires de mise à jour

### Données backend
- `GET /materials/NEODYMIUM` → identité, catégorie
- `GET /materials/NEODYMIUM/risk` → score, indicateurs, producteurs
- `GET /gdelt/alerts/NEODYMIUM` → alertes récentes
- `GET /indicators/hhi/NEODYMIUM` → données HHI détaillées

### États possibles
- **Données chargées** : affichage normal
- **Chargement** : indicateur de progression
- **Erreur API** : message utilisateur avec suggestion de réessayer
- **Données obsolètes** (>24h) : badge "Données anciennes"

---

## Vue 2 : Alertes stratégiques

### URL
`/flux-strategiques/alerts?material=NEODYMIUM&region=EU27&period=72h`

### Layout
```
+-------------------------------------------------------------------------+
| [Logo]  Module FluxStrategiques  [Menu: Matériau|Alertes|Comparer]     |
+-------------------------------------------------------------------------+
| Alertes stratégiques - NEODYMIUM (EU27) - 72 dernières heures           |
|                                                                         |
| +----------------+  +----------------+  +----------------+              |
| | Tous (24)      |  | Conflits (8)   |  | Manifestations|              |
| |                |  |                |  | (12)          |              |
| +----------------+  +----------------+  +----------------+              |
|                                                                         |
| +---------------------------------------------------------------------+ |
| | [ICÔNE CONFLIT] 2026-01-02 08:30 - Chine / Mongolie-Intérieure      | |
| |   Tensions frontalières avec la Russie, score CAMEO: 7/10           | |
| |   Impact estimé: Élevé • [VOIR SUR LA CARTE]                        | |
| +---------------------------------------------------------------------+ |
| | [ICÔNE MANIF] 2026-01-02 07:15 - USA / Washington DC                | |
| |   Manifestation pro-climat devant le Département du Commerce        | |
| |   Impact estimé: Faible • [VOIR SUR LA CARTE]                       | |
| +---------------------------------------------------------------------+ |
| | [ICÔNE SANCTION] 2026-01-01 22:45 - UE / Bruxelles                  | |
| |   Nouvelle régulation sur l'importation de terres rares             | |
| |   Impact estimé: Moyen • [VOIR SUR LA CARTE]                        | |
| +---------------------------------------------------------------------+ |
|                                                                         |
| ## Carte des alertes (optionnel - toggle)                              |
| +---------------------------------------------------------------------+ |
| |                                [CARTE LEAFLET]                      | |
| |                                • Points rouges: alertes récentes    | |
| +---------------------------------------------------------------------+ |
|                                                                         |
| ## Statistiques                                                        |
| • Alertes par type: Conflits 33%, Manifestations 50%, Sanctions 17%    |
| • Par région: Asie 60%, Europe 25%, Amériques 15%                      |
| • Tendance: +15% vs période précédente                                 |
+-------------------------------------------------------------------------+
```

### Composants
1. **Filtres** : Matériau, région, période (24h/72h/7j), type d'événement, sévérité
2. **Liste d'alertes** : Carte par événement avec icône, timestamp, localisation, description, score CAMEO, impact estimé
3. **Carte interactive** (optionnelle) : Visualisation géographique des alertes
4. **Statistiques** : Répartition par type, région, tendance

### Données backend
- `GET /gdelt/alerts/NEODYMIUM?region=EU27&hours=72` → liste filtrée
- `GET /gdelt/geo/NEODYMIUM` → données géolocalisées (si disponible)

### Interactions
- Cliquer sur une alerte → afficher détails complets
- Cliquer "VOIR SUR LA CARTE" → centrer la carte sur l'événement
- Changer filtre → rechargement automatique (debounce 500ms)

---

## Vue 3 : Comparaison

### URL
`/flux-strategiques/compare?materials=NEODYMIUM,DYSPROSIUM,GALLIUM`

### Layout
```
+-------------------------------------------------------------------------+
| [Logo]  Module FluxStrategiques  [Menu: Matériau|Alertes|Comparer]     |
+-------------------------------------------------------------------------+
| Comparaison: NEODYMIUM vs DYSPROSIUM vs GALLIUM (EU27)                  |
|                                                                         |
| +----------------+  +----------------+  +----------------+              |
| | NEODYMIUM      |  | DYSPROSIUM     |  | GALLIUM        |              |
| | 68/100         |  | 72/100         |  | 45/100         |              |
| | ÉLEVÉ          |  | ÉLEVÉ          |  | MODÉRÉ         |              |
| +----------------+  +----------------+  +----------------+              |
|                                                                         |
| ## Indicateurs comparés                                                |
| +----------------------+-----------+-----------+-----------+           |
| | Indicateur           | Nd        | Dy        | Ga        |           |
| | Concentration        | 92 (35%)  | 88 (40%)  | 65 (25%)  |           |
| | Géopolitique         | 75 (30%)  | 70 (25%)  | 40 (20%)  |           |
| | Prix                 | 45 (20%)  | 60 (20%)  | 35 (15%)  |           |
| | Dépendance           | 60 (10%)  | 55 (10%)  | 70 (25%)  |           |
| | Régional             | 55 (5%)   | 50 (5%)   | 30 (15%)  |           |
| +----------------------+-----------+-----------+-----------+           |
|                                                                         |
| ## Recommandations                                                     |
| +---------------------------------------------------------------------+ |
| | **NEODYMIUM** : Priorité haute - diversification approvisionnement  | |
| | **DYSPROSIUM** : Priorité haute - surveillance accrue tension Chine | |
| | **GALLIUM** : Priorité moyenne - renforcement stocks de sécurité    | |
| +---------------------------------------------------------------------+ |
|                                                                         |
| ## Graphique radar (optionnel)                                         |
| +---------------------------------------------------------------------+ |
| |                          [GRAPHIQUE RADAR]                          | |
| |                          (5 axes = indicateurs)                     | |
| +---------------------------------------------------------------------+ |
+-------------------------------------------------------------------------+
```

### Composants
1. **Sélection matériaux** : Liste déroulante ou chips pour choisir 2-3 matériaux max
2. **Scores comparés** : Affichage côte à côte des scores globaux
3. **Tableau indicateurs** : Matrice matériaux × indicateurs avec scores et contributions
4. **Recommandations** : Texte généré par le backend pour chaque matériau
5. **Graphique radar** (optionnel) : Visualisation des profils de risque

### Données backend
- `GET /compare?materials=NEODYMIUM,DYSPROSIUM,GALLIUM&region=EU27` → données comparatives
- (Option) `POST /compare` avec payload JSON pour compatibilité

### Interactions
- Ajouter/retirer un matériau → mise à jour automatique
- Survoler un score dans le tableau → tooltip avec explication
- Cliquer sur un matériau dans l'en-tête → navigation vers sa page détaillée

---

## Vue 4 : Carte (optionnelle)

### URL
`/flux-strategiques/map?material=NEODYMIUM`

### Layout
```
+-------------------------------------------------------------------------+
| [Logo]  Module FluxStrategiques  [Menu: Matériau|Alertes|Comparer]     |
+-------------------------------------------------------------------------+
| Carte des risques - NEODYMIUM (EU27)                                    |
|                                                                         |
| +---------------------------------------------------------------------+ |
| | [CARTE LEAFLET PLEINE LARGEUR]                                      | |
| | • Cercles rouges/jaunes/verts = producteurs (taille = part marché)  | |
| | • Lignes bleues = flux commerciaux majeurs                          | |
| | • Marqueurs d'alerte = événements GDELT récents                     | |
| | • Régions colorées = importateurs dépendants                        | |
| +---------------------------------------------------------------------+ |
|                                                                         |
| +----------------+  +----------------+  +----------------+              |
| | Producteurs    |  | Flux           |  | Alertes        |              |
| | [X] Chine      |  | [X] Chine→UE   |  | [X] Conflits   |              |
| | [X] USA        |  | [X] USA→Japon  |  | [X] Manifest.  |              |
| | [ ] Australie  |  | [ ] Autres     |  | [ ] Sanctions  |              |
| +----------------+  +----------------+  +----------------+              |
|                                                                         |
| ## Légende                                                            |
| • Producteur: ● Grande part (≥20%) ● Moyenne (5-20%) ● Faible (<5%)   |
| • Flux: ───► Fort (≥1M tonnes) ──► Moyen (100k-1M) ─► Faible (<100k)  |
| • Alertes: 🔴 Conflit 🟡 Manifestation 🔵 Sanction                     |
+-------------------------------------------------------------------------+
```

### Composants
1. **Carte Leaflet/OpenStreetMap** avec couches contrôlables
2. **Contrôles des couches** : Cases à cocher pour producteurs/flux/alertes/régions
3. **Légende interactive** : Explication des symboles et échelles
4. **Popup d'information** : Détails au clic sur un élément

### Données backend
- `GET /materials/NEODYMIUM/producers` → producteurs géolocalisés (à créer)
- `GET /gdelt/geo/NEODYMIUM` → alertes géolocalisées
- (Option) `GET /materials/NEODYMIUM/trade-flows` → flux commerciaux

### Interactions
- Zoom/pan sur la carte
- Cliquer sur un producteur → popup avec détails (part, risque, tendance)
- Activer/désactiver des couches → mise à jour visuelle
- Survoler un flux → afficher volume et risque

---

## Navigation générale

### Menu principal
- **Matériau** : Page détaillée pour un matériau sélectionné
- **Alertes** : Liste filtrée des alertes stratégiques
- **Comparer** : Comparaison de 2-3 matériaux
- **Carte** : Visualisation géographique (optionnel)

### Sélecteur de région
- **EU27** : Union européenne (défaut)
- **USA** : États-Unis
- **CHN** : Chine
- **Global** : Perspective mondiale

### Responsive design
- **Desktop** (>1024px) : Layout complet avec sidebar optionnelle
- **Tablette** (768-1024px) : Layout à une colonne, menu hamburger
- **Mobile** (<768px) : Contenu empilé verticalement, interactions tactiles

---

## Principes d'implémentation

### 1. Progressive enhancement
- Version de base : HTML sémantique + CSS
- Version enrichie : JavaScript pour interactions avancées
- Fallback : Si JavaScript désactivé, navigation entre pages HTML complètes

### 2. Accessibilité
- Contrastes suffisants (WCAG AA)
- Textes alternatifs pour les icônes
- Navigation au clavier supportée
- Balises ARIA appropriées

### 3. Performance
- Chargement lazy des composants lourds (carte, graphiques)
- Cache des données API (5 minutes)
- Images optimisées (SVG pour les icônes)
- Bundle JavaScript minimal (<200kB compressé)

---
*Wireframes textuels v1.0 - 2026-01-02*

**Prochaines étapes** :
1. Validation des wireframes
2. Conception de l'architecture frontend (Étape 3)
3. Création des templates HTML de base