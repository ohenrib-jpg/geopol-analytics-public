"""Jeux d'essai des rapports IA : un rapport « tel que le modèle l'écrit » avec ses défauts réels (audit rapports, 8 octobre 2026) :
balises [CAUSAL] aux deux formats, schéma en caractères de boîte, renvois à des sources inexistantes, « Supplementary Reference
Sources » de mémoire, repères de graphique, scénarios, tableau de veille, lieux stratégiques."""

from datetime import datetime, timedelta

NOW = datetime(2026, 10, 8, 16, 0, 0)

SNAPSHOT = {
    'snapshot_at': '2026-10-08T15:58:12+00:00',
    'fear_greed_market': {'value': 34, 'classification': 'Fear', 'components': {'vix': 28, 'momentum': 41, 'safe_haven': 22, 'breadth': 45}},
    'vix': {'value': 23.6},
    'indices': {
        '^GSPC': {'name': 'S&P 500', 'price': 5842.31, 'change_percent': -0.51},
        '^FCHI': {'name': 'CAC 40', 'price': 7411.2, 'change_percent': 0.12},
        '^N225': {'name': 'Nikkei 225', 'price': 38210.55, 'change_percent': -1.2},
        '^GDAXI': {'name': 'DAX', 'price': 0, 'change_percent': 0},
    },
    'commodities': {
        'BZ=F': {'name': 'Brent Crude', 'price': 103.4, 'change_percent': 2.8},
        'GC=F': {'name': 'Gold', 'price': 2711.8, 'change_percent': 0.4},
        'HG=F': {'name': 'Copper', 'price': 'nan', 'change_percent': 0},
    },
    'facteur_z_sectors': [
        {'id': 'energie', 'z': 2.4, 'interp': 'Divergence forte presse/réseaux'},
        {'id': 'defense', 'z': 1.3, 'interp': 'Divergence modérée'},
        {'id': 'tech', 'z': 0.2, 'interp': 'Alignés'},
    ],
    'quant_lab': {'carry_trade': {'cpi_score': 44, 'cpi_level': 'Modéré'}, 'logistics': {'score': 61, 'level_label': 'Élevé'}},
}

TITLES = [
    ("Le pétrole bondit après de nouvelles sanctions contre l'Iran", 'Le Monde', 'Brent au-dessus de 100 dollars, les marchés craignent une escalade dans le détroit d’Ormuz.'),
    ('La BCE maintient ses taux directeurs face à une inflation tenace', 'Les Echos', 'La banque centrale européenne souligne les risques sur les prix de l’énergie.'),
    ('Oil prices jump as Hormuz shipping risk rises', 'Reuters', 'Tanker insurance rates climb as the strait faces renewed threats.'),
    ('Wall Street closes lower as Treasury yields climb', 'Bloomberg', 'The S&P 500 fell as investors weighed rate expectations.'),
    ('China tightens export controls on rare earth metals', 'FT', 'New licensing requirements affect gallium and germanium supply chains.'),
    ("Frappes de missiles sur Kharkiv : l'armée ukrainienne dénonce une escalade", 'France 24', 'Nouvelle vague de frappes sur les infrastructures énergétiques.'),
    ('Cessez-le-feu à Gaza : les négociations reprennent au Caire', 'Al Jazeera', 'Les médiateurs évoquent une trêve de plusieurs semaines.'),
    ('Ransomware attack hits hospital network, officials blame state hackers', 'BBC', 'Investigators point to an APT group linked to a foreign state.'),
    ('Corée du Nord : nouveau tir de missile hypersonique', 'Le Figaro', 'Séoul et Tokyo convoquent une réunion de sécurité.'),
    ('Mer Rouge : les armateurs détournent leurs navires par le Cap', 'Les Echos', 'Le fret maritime renchérit de 18 % sur la route Asie-Europe.'),
    ('Sanctions occidentales : la Russie contourne le plafonnement du prix du pétrole', 'Reuters', 'Une flotte fantôme transporte des millions de barils.'),
    ('Taïwan : exercices militaires chinois dans le détroit', 'NHK', 'Pékin parle de « mesures nécessaires » face aux livraisons d’armes.'),
]


def articles(n_extra=0):
    out = []
    for i, (title, source, content) in enumerate(TITLES):
        out.append({'id': 100 + i, 'title': title, 'source': source, 'content': content,
                    'pub_date': (NOW - timedelta(hours=2 + i * 3)).strftime('%Y-%m-%d %H:%M:%S'),
                    'detailed_sentiment': ['negative', 'neutral_negative', 'negative', 'neutral_negative', 'negative', 'negative',
                                           'neutral_positive', 'negative', 'negative', 'neutral_negative', 'negative', 'negative'][i],
                    'link': f'https://exemple.org/a/{100 + i}', 'themes': []})
    out.append({'id': 900, 'title': 'NBA : les Lakers s’imposent après prolongation', 'source': 'L’Équipe', 'content': '',
                'pub_date': (NOW - timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'), 'link': 'https://exemple.org/a/900', 'themes': []})
    out.append({'id': 901, 'title': '大宗商品价格上涨与石油制裁', 'source': 'Xinhua', 'content': '',
                'pub_date': (NOW - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S'), 'link': 'https://exemple.org/a/901',
                'analysis_model': 'deferred', 'sentiment_score': 0.0, 'roberta_score': 0.0, 'sentiment_confidence': 0.0, 'themes': []})
    return out


REPORT_FR = """## Points clés
- Le Brent dépasse 103 dollars (+2,8 %) sur fond de risque dans le détroit d'Ormuz [1][3].
- La BCE maintient ses taux ; l'inflation énergétique reste le principal risque [2].
- Les contrôles chinois sur les terres rares renchérissent les chaînes d'approvisionnement [5].
- L'indice Fear & Greed (34) traduit une prudence marquée des investisseurs.

## 1. Synthèse exécutive — marchés et stratégie
Les marchés intègrent une prime de risque géopolitique croissante autour du détroit d'Ormuz [1, 3]. Le Brent atteint 103,4 dollars
et le S&P 500 recule de 0,51 % . Les sanctions sur la flotte fantôme russe [11] prolongent la tension sur l'offre . [CAUSAL: sanctions sur l'Iran -> hausse du Brent au-dessus de 100 dollars (confiance: haute)]

Une affirmation sans source réelle est ici [75], et une valeur de référence [2026] reste intacte.

<!-- CHART:fear_greed_gauge -->

## 2. Indicateurs financiers et trajectoires
Le VIX à 23,6 signale une volatilité modérée. La BCE conserve ses taux [2] tandis que Wall Street cède du terrain [4].

[Escalade au Golfe]
   │
   ▼ (Confidence: High)
[Brent au-dessus de 100 dollars]

- Dates clés :
  - 15 octobre : réunion de la BCE
  - 20 octobre : publication de l'IPC américain
- Indicateurs à suivre : VIX, spread de crédit

## 3. Matières premières et dépendances critiques
Le Brent progresse de 2,8 % [1, 3] ; l'or reste stable. Les licences chinoises sur le gallium et le germanium [5] pèsent sur les semi-conducteurs.
Le fret en mer Rouge renchérit de 18 % [10]. [CAUSAL: détournement des navires par le Cap -> hausse du coût du fret (confidence: medium)]

## 4. Dynamiques régionales et flux commerciaux
En Asie, les exercices chinois près de Taïwan [12] alimentent la prudence ; en Europe, la dépendance énergétique demeure [2, 6].

## 5. Scénarios d'évolution économique et stratégique
### Scénario A — Escalade contenue
**Probabilité :** probable — signaux convergents dans plusieurs sources indépendantes [1, 3, 11]
**Horizon :** 1-3 mois
**Hypothèse directrice :** les sanctions durcissent l'offre sans fermeture du détroit.
**Indicateurs avancés :** primes d'assurance des pétroliers, spread Brent-WTI.
**Impact stratégique :** inflation énergétique persistante en Europe.

### Scénario B — Désescalade négociée
**Probabilité :** plausible — signaux partiels [7]
**Horizon :** 3-12 mois
**Hypothèse directrice :** une trêve régionale détend les prix.
**Indicateurs avancés :** reprise des pourparlers, baisse du VIX.
**Impact stratégique :** repli du Brent sous 90 dollars.

### Scénario C — Fermeture du détroit
**Probabilité :** peu probable — très peu de signaux directs
**Horizon :** 1-3 mois
**Hypothèse directrice :** incident naval majeur.
**Indicateurs avancés :** déploiements navals, coupures GPS.
**Impact stratégique :** choc d'offre, Brent au-delà de 130 dollars.

## 6. Signaux faibles et alertes avancées
Les cyberattaques attribuées à des acteurs étatiques se multiplient [8]. Le facteur Z de l'énergie (2,4) signale une divergence entre presse et réseaux.

## 7. Points de veille et dates clés
| Date | Événement | Pourquoi c'est important |
|---|---|---|
| 15 octobre | Réunion de la BCE | Trajectoire des taux |
| 20 octobre | IPC américain | Anticipations de la Fed |

### Supplementary Reference Sources
- FMI, Perspectives de l'économie mondiale
- Banque mondiale
- BRI
"""

REPORT_EN = REPORT_FR.replace('Points clés', 'Key takeaways').replace('Synthèse exécutive', 'Executive summary')
