"""
Flask/services/report_labels.py
Libellés fixes des rapports IA, en français et en anglais (audit rapports A3 : un rapport « (EN) » portait des étiquettes
françaises — « Matière », « Cours », « Interprétation », « Annexe — Sources du rapport » — écrites en dur dans les
générateurs de blocs).

Usage : `L = labels('fr')` puis `L['kpi_vix']`. Toute langue inconnue retombe sur l'anglais ; une clé manquante lève
KeyError dans les tests (test_report_labels vérifie que fr et en ont exactement les mêmes clés).
"""

from typing import Dict

_FR: Dict[str, str] = {
    # types de rapport
    'type_economique-strategique': 'Analyse économique et stratégique',
    'type_geopolitique-securite': 'Analyse géopolitique et sécuritaire',
    'type_economique': 'Analyse économique',
    'type_geopolitique': 'Analyse géopolitique',
    'type_securite': 'Analyse sécuritaire',
    'type_synthese': 'Synthèse stratégique',
    'type_oracle': 'Analyse prospective Oracle',
    'type_default': 'Rapport d\'analyse',
    # couverture
    'brand': 'GEOPOL Analytics',
    'brand_tagline': 'Veille stratégique et outils géopolitiques',
    'edition': 'Édition du {date}',
    'data_as_of': 'Données au {ts} UTC',
    'generated_at': 'Généré le {ts}',
    'degraded_title': 'Mode dégradé — analyse automatique indisponible',
    'degraded_text': 'Les graphiques et les données restent à jour ; le texte d\'analyse n\'a pas pu être produit ({error}).',
    'meta_corpus': '{n} articles lus (sur {pool} de la fenêtre de {hours} h)',
    'meta_cited': '{n} sources citées',
    'meta_cited_one': '1 source citée',
    'meta_rag': '{n} documents de la base documentaire',
    'meta_rag_one': '1 document de la base documentaire',
    'meta_window': 'Fenêtre : {hours} h',
    # chiffres clés
    'kpi_fear_greed': 'Fear & Greed', 'kpi_vix': 'VIX', 'kpi_sp500': 'S&P 500', 'kpi_brent': 'Brent',
    'kpi_gold': 'Or', 'kpi_cac40': 'CAC 40', 'kpi_articles': 'Articles lus', 'kpi_cited': 'Sources citées',
    'kpi_negative': 'Part négative', 'kpi_causal': 'Chaînes causales',
    'kpi_unit_percent': '%',
    # structure
    'takeaways': 'Points clés',
    'toc': 'Sommaire',
    'annex_sources': 'Annexe — Sources citées',
    'annex_rag': 'Documents de la base documentaire',
    'annex_uncited': 'Articles lus mais non cités ({n})',
    'annex_none': 'Aucune source citée dans le texte.',
    'annex_also': 'repris par {sources}',
    'data_tag': 'Données', 'colon': '\u00a0: ',
    'annex_data': 'Données de marché et indicateurs — instantané du {ts} UTC (Yahoo Finance, FRED, indicateurs de la plateforme)',
    'lik_basis': 'Justification',
    'cc_title': 'Contrôle automatique des citations',
    'cc_summary': '{flagged} alerte(s) sur {checked} phrases contrôlées ; {uncheckable} phrases non vérifiables (sans nom ni chiffre).',
    'cc_note': ("Détecteur d'alertes, pas un verdict : chaque phrase qui cite des articles est comparée au titre et à l'extrait "
                "que le modèle a reçus (nombres, noms propres, vocabulaire). Un nom traduit ou un fait situé au-delà de l'extrait "
                "peut déclencher une alerte à tort ; une affirmation abstraite n'est pas vérifiable. Rien n'a été retiré du rapport."),
    'cc_number_unsourced': 'Nombre absent des sources', 'cc_misattributed': 'Source probablement mal numérotée',
    'cc_weak_support': 'Peu d\'éléments retrouvés dans les sources citées',
    'cc_no_overlap': 'Presque aucun mot en commun avec les sources citées',
    'cc_fragile_only': 'Ne repose que sur des sources à attribuer (média d\'État, partisan, opinion, réseau social, agrégateur)',
    'cc_missing': 'Introuvable', 'cc_suggest': 'Voir plutôt', 'cc_refs': 'Renvois',
    'dangling_note': '{n} renvoi(s) à des sources inexistantes ont été retirés du texte.',
    'method': 'Notice méthodologique',
    'method_scale': ('Échelle de probabilité — probable : signaux convergents dans plusieurs sources indépendantes ; '
                     'plausible : signaux présents mais partiels ou contestés ; peu probable : possible, peu de signaux.'),
    'disclaimer': ('Document d\'aide à l\'analyse issu de sources ouvertes. Il ne constitue ni un conseil en investissement '
                   'ni une prévision certaine ; vérifier les faits essentiels dans les sources citées.'),
    'filter_fallback': ('Le filtre thématique n\'a retenu aucun article : le corpus est composé des articles les plus récents, '
                        'sans tri par thème.'),
    'method_omitted': ('Sur {relevant} articles pertinents, {omitted} n\'ont pas pu être transmis au modèle (plafond de taille ou '
                       'de part par source) : la sélection privilégie la pertinence, la fraîcheur et l\'équilibre entre thèmes.'),
    'method_partial': 'Lecture partielle de la fenêtre : les articles antérieurs au {oldest} UTC n\'ont pas été lus.',
    # figures
    'fig_prefix': 'Figure',
    'fig_fear_greed': 'Indice Fear & Greed', 'fig_indices': 'Indices et devises', 'fig_commodities': 'Matières premières',
    'fig_facteur_z': 'Facteur Z — divergence presse / réseaux sociaux', 'fig_quant_lab': 'Quant Lab — synthèse',
    'fig_energy': 'Sécurité énergétique (indice ESI)', 'fig_sentiment_timeline': 'Évolution du sentiment dans la presse',
    'fig_sentiment_distribution': 'Répartition des sentiments', 'fig_theme_distribution': 'Répartition par thème',
    'fig_commodities_evolution': 'Matières premières — évolution sur 3 mois (base 100)',
    'fig_market_indices': 'Indices boursiers — évolution sur 3 mois (base 100)',
    'fig_satellite': 'Observation satellite — {place}',
    'col_index': 'Indice', 'col_commodity': 'Matière', 'col_level': 'Cours', 'col_change': 'Variation',
    'col_sector': 'Secteur', 'col_z': 'Divergence Z', 'col_interp': 'Interprétation',
    'vix_label': 'VIX (volatilité)', 'vol_high': 'Élevée', 'vol_mod': 'Modérée', 'vol_low': 'Basse',
    'z_mean': '|Z| moyen : {z}',
    'z_note': ('Z = (sentiment des réseaux − sentiment de la presse) ÷ 20, chacun sur 0-100 (3 jours) ; Z > 0 : réseaux plus positifs. '
               'Écart de sentiments mis à l\'échelle, pas un test statistique : |Z| ≥ 1,2 = divergence (écart de 24 points), '
               '|Z| ≥ 2 = écart marqué (40 points).'),
    'source': 'Source', 'source_yahoo': 'Yahoo Finance', 'source_yahoo_fred': 'Yahoo Finance / FRED',
    'snapshot_redis': 'Cache temps réel GEOPOL', 'coordinates': 'Coordonnées',
    'signals_active': 'Signaux actifs', 'transitions_next': 'Transitions imminentes',
    'q_carry': 'Pression du carry trade (CPI)', 'q_cascade': 'Indice de cascade de crise (CCI)',
    'q_corr': 'Corrélations dynamiques', 'q_regime': 'Régime de marché', 'q_logistics': 'Stress logistique (LSI)',
    'esi_title': 'Indice de sécurité énergétique',
    'fg_extreme_fear': 'Peur extrême', 'fg_fear': 'Peur', 'fg_neutral': 'Neutre', 'fg_greed': 'Cupidité',
    'fg_extreme_greed': 'Cupidité extrême', 'fg_axis_left': 'Peur', 'fg_axis_right': 'Cupidité',
    # sentiments
    'sent_positive': 'Positif', 'sent_neutral_positive': 'Neutre+', 'sent_neutral_negative': 'Neutre−',
    'sent_negative': 'Négatif', 'sent_unscored': 'Non analysé',
    'chart_articles_per_day': 'Articles / jour', 'chart_articles_per_6h': 'Articles / 6 h', 'chart_articles': 'Articles', 'chart_variation': 'Variation (%)',
    'chart_total': 'TOTAL', 'chart_detail': 'Détail', 'chart_split': 'Répartition', 'chart_other': 'Autre',
    'chart_sentiment_col': 'Sentiment', 'chart_count_col': 'Articles', 'chart_pct_col': '%',
    'legend_sentiment_timeline': ('Source : analyse de sentiment des articles de presse (modèle RoBERTa). Les articles non encore '
                                  'analysés ne sont pas comptés. Période : {period}.'),
    'legend_sentiment_distribution': 'Répartition du sentiment de {n} articles analysés (les articles non analysés sont exclus).',
    'legend_theme_distribution': 'Répartition thématique de {n} articles ; chaque barre montre le sentiment par thème.',
    'legend_commodities_evolution': 'Source : Yahoo Finance. Variation sur 3 mois, base 100 au début de période.',
    'legend_market_indices': 'Source : Yahoo Finance. Variation sur 3 mois, base 100 au début de période.',
    'period_range': '{a} au {b}',
    # chaînes causales et scénarios
    'causal_title': 'Chaîne causale', 'causal_cause': 'Cause', 'causal_effect': 'Conséquence',
    'scen_summary': 'Synthèse des scénarios', 'scen_col_name': 'Scénario', 'scen_col_likelihood': 'Probabilité',
    'scen_col_horizon': 'Horizon', 'likelihood': 'Probabilité', 'horizon': 'Horizon',
    'lik_probable': 'probable', 'lik_plausible': 'plausible', 'lik_unlikely': 'peu probable',
    # satellite
    'sat_section': 'Observations satellite', 'sat_source': 'Source', 'sat_dnb': 'VIIRS — lumières nocturnes',
    'sat_fc': 'VIIRS — fausses couleurs (M3-I3-M11)', 'sat_m11': 'VIIRS — fausses couleurs (M11-I2-I1)',
    # satellite : dates et absences (audit satellite, 4.2)
    'sat_day': 'images de la journée UTC du {day} (NASA GIBS)', 'sat_missing': 'Indisponible',
    'sat_none': 'Aucune image disponible pour la journée UTC du {day}',
    'sat_why_blank': 'aucune image sur cette zone ce jour-là', 'sat_why_service_error': 'erreur du service',
    'sat_why_http': 'le service a répondu {status}', 'sat_why_too_small': 'réponse trop courte pour être une image',
    'sat_why_unreadable': 'image illisible', 'sat_why_unreachable': 'GIBS injoignable',
    'hemi_n': 'N', 'hemi_s': 'S', 'hemi_e': 'E', 'hemi_w': 'O',
    # actions
    'print': 'Imprimer', 'pdf': 'Télécharger le PDF', 'back': 'Retour', 'archive': 'Archives des rapports',
    # Fear & Greed : sous-scores (lot 1 du 15 octobre 2026 : « Vix 81 » à côté d'un VIX à 15 était illisible)
    'fg_comp_vix': 'Sous-score de volatilité (VIX)', 'fg_comp_momentum': 'Sous-score de tendance (S&P 500)',
    'fg_comp_safe_haven': 'Sous-score valeur refuge (or)', 'fg_comp_breadth': 'Sous-score d\'ampleur (grands indices)',
    'fg_comp_factor_z': 'Sous-score de dissonance (Facteur Z)',
    'fg_weight': 'poids {w}\u00a0%',
    'fg_in_vix': 'VIX à {v}', 'fg_in_momentum': 'S&P 500 {v}', 'fg_in_safe_haven': 'or {v}',
    'fg_in_breadth': '{up} indice(s) sur {n} en hausse', 'fg_in_factor_z': '|Z| moyen {v}',
    'fg_note': ('Chaque sous-score va de 0 (peur) à 100 (cupidité) ; ce n\'est pas un niveau de marché : un VIX bas donne un sous-score '
                'de volatilité élevé.'),
    'fg_note_weights': 'Les poids affichés sont ceux de l\'indice composite.',
    'fg_coverage': 'Composants disponibles : {c}\u00a0% du poids total.',
    # Facteur Z : statut du tableau et lecture du signe
    'z_st_marked': 'Écart marqué (|Z| ≥ 2) : {list}.',
    'z_st_div': ('Aucun secteur n\'atteint le seuil d\'écart marqué (|Z| ≥ 2). Écart le plus marqué observé : {name} ({z}) — '
                 'seuil de divergence (|Z| ≥ 1,2) franchi, seuil d\'écart marqué non atteint.'),
    'z_st_none': ('Aucun secteur n\'atteint le seuil de divergence (|Z| ≥ 1,2). Écart le plus marqué observé : {name} ({z}) — '
                  'seuils non atteints.'),
    'z_volumes': 'presse : {r} articles · réseaux : {s} publications',
    'z_read_social_strong': 'Réseaux sociaux nettement plus positifs que la presse — euphorie retail possible',
    'z_read_social': 'Réseaux sociaux un peu plus positifs que la presse',
    'z_read_aligned': 'Narratifs alignés — pas de dissonance notable',
    'z_read_press': 'Réseaux sociaux un peu moins positifs que la presse',
    'z_read_press_strong': 'Réseaux sociaux nettement moins positifs que la presse — scepticisme du public possible',
    # méthodologie du Facteur Z (fin de rapport)
    'zm_title': 'Facteur Z — méthodologie',
    'zm_sector': ('Le tableau du Facteur Z est celui de la plateforme par secteur (module Investo-Meter). Pour chaque secteur, GEOPOL '
                  'calcule sur les trois derniers jours le sentiment moyen des articles de presse et celui des publications de réseaux '
                  'sociaux dont le texte contient les mots-clés du secteur (score de sentiment de −1 à +1, ramené sur 0-100), puis '
                  'Z = (sentiment des réseaux − sentiment de la presse) ÷ 20. Z > 0 : les réseaux sont plus positifs que la presse ; '
                  'Z < 0 : moins positifs.'),
    'zm_scale': ('C\'est un écart de sentiments mis à l\'échelle, pas un écart-type ni un test statistique : |Z| ≥ 1,2 (écart de 24 points) '
                 'marque une divergence au sens de la plateforme, |Z| ≥ 2 (écart de 40 points) un écart marqué. Un secteur sans article '
                 'ou sans publication n\'est pas mesuré ; l\'appartenance à un secteur repose sur des mots-clés, et le sentiment est '
                 'calculé automatiquement.'),
    'zm_feed': ('Le |Z| moyen alimente le sous-score « dissonance » (15\u00a0%) de l\'indice Fear & Greed : plus il est élevé, '
                'plus ce sous-score baisse.'),
    'zm_global': ('Le Facteur Z global (V3.2), calculé à part sur l\'ensemble de la presse et des réseaux (décalage de 6 h, lissage '
                  'Savitzky-Golay, validation par bootstrap), est décrit dans la page Méthodologie, §3.2.'),
    # relations causales
    'cr_label': 'Relation', 'cr_causal': 'causalité documentée', 'cr_precursor': 'signal précurseur', 'cr_association': 'association',
    'cr_causal_tip': 'Mécanisme décrit dans les sources du corpus.',
    'cr_precursor_tip': 'Phénomène observé avant l\'autre, sans mécanisme établi par les sources.',
    'cr_association_tip': 'Évolutions concomitantes ; aucun lien causal établi.',
    'cf_label': 'Confiance du modèle', 'cf_high': 'élevée', 'cf_medium': 'moyenne', 'cf_low': 'faible',
    'cf_tip': 'Estimation déclarée par le modèle, non mesurée : elle ne remplace pas la corroboration.',
    'cco_label': 'Corroboration', 'cco_n': '{n} sources distinctes', 'cco_one': '1 source', 'cco_none': 'aucune source citée',
    'cco_fragile': 'sources à attribuer seulement', 'cco_of_which': 'dont {k} à attribuer',
    'cco_tip': ('Calculée par le système d\'après les articles cités dans le paragraphe : nombre de sources (éditeurs) distinctes. '
                'Médias d\'État, partisans, d\'opinion, réseaux sociaux et agrégateurs sont des sources à attribuer : '
                'ils ne comptent pas comme corroboration.'),
    'cs_label': 'Sources',
    # notice méthodologique en trois couches
    'ml_source': 'Données sources', 'ml_derived': 'Analyses dérivées', 'ml_synth': 'Synthèse du rapport',
    'ml_source_lead': 'Ce que GEOPOL a lu ou relevé :',
    'ml_derived_lead': 'Résultats calculés par GEOPOL à partir de ces données (utilisés seulement quand ils figurent ici) :',
    'ml_synth_lead': 'Ce que le modèle a fait de ces éléments :',
    'ml_articles': ('{selected} articles de presse retenus sur {pool} dans la fenêtre de {hours} h ({off_topic} hors sujet écartés, '
                    '{duplicates} doublons fusionnés).'),
    'ml_articles_nowin': '{selected} articles de presse retenus.',
    'ml_market': 'Données de marché relevées le {ts} UTC : {list}.',
    'ml_rag': '{n} document(s) de la base documentaire de GEOPOL (archives), transmis au modèle.',
    'ml_satellite': ('Observations satellite : {places}. Images insérées par le système ; le modèle ne les voit pas et ne les '
                     'interprète pas.'),
    'ml_figs': 'Figures produites par le système : {n} (le modèle n\'en reçoit pas l\'image).',
    'ml_figs_unread': ' Données non transmises au modèle : {unread}.',
    'ml_model': 'Modèle : {model}.', 'ml_model_fb': 'Modèle : {model} (repli depuis {origin}).',
    'ml_sent': 'Texte transmis au modèle : environ {k} milliers de caractères.',
    'ml_retained': 'Retenu par le rapport : {cited} articles cités sur {selected} lus ({pct}\u00a0%).',
    'ml_retained_data': ' {data} renvoi(s) aux données de marché.',
    'ml_retained_chains': ' {chains} relation(s) causale(s).',
    'ml_causal': ('Relations causales : le type de relation et la confiance sont déclarés par le modèle ; la corroboration est '
                  'calculée par le système à partir des articles cités dans le paragraphe.'),
    'ml_qa': 'Contrôle automatique des citations : {flagged} alerte(s) sur {checked} phrases contrôlées (détail dans la version web).',
    'ml_unknown': 'Le détail des données transmises au modèle n\'est pas disponible pour ce rapport.',
    # noms des familles de données (couche « données sources » / « analyses dérivées »)
    'res_indices': 'indices boursiers et devises', 'res_commodities': 'matières premières', 'res_vix': 'VIX',
    'res_macro_weo': 'prévisions macroéconomiques du FMI', 'res_macro_credit_gap': 'écart de crédit BRI',
    'res_macro_reer': 'taux de change effectifs réels BRI', 'res_macro_property': 'prix immobiliers BRI',
    'res_macro_credit_total': 'crédit total BRI', 'res_energy_mix': 'mix énergétique G7 + Russie',
    'res_energy_france_realtime': 'production électrique française en temps réel', 'res_fear_greed_crypto': 'indice Fear & Greed des cryptomonnaies',
    'res_fear_greed_market': 'indice Fear & Greed des marchés (composite)', 'res_facteur_z': 'Facteur Z global (dissonance presse / réseaux)',
    'res_facteur_z_sectors': 'Facteur Z sectoriel', 'res_flux_risk': 'scores de risque de la chaîne d\'approvisionnement',
    'res_energy_security': 'indice de sécurité énergétique (ESI)', 'res_maslow_pyramid': 'pyramide de Maslow souverain',
    'res_carry_trade': 'pression du carry trade (CPI)', 'res_cascade': 'indice de cascade de crise (CCI)',
    'res_correlations': 'corrélations dynamiques', 'res_regime': 'régime de marché', 'res_logistics': 'stress logistique (LSI)',
    'res_transit_volumes': 'trafic des passages maritimes', 'res_rss_maritime': 'signaux maritimes issus de la presse',
    'res_game_theory': 'théorie des jeux (scénarios de tension)', 'res_sentiment_stats': 'statistiques de sentiment du corpus',
    'res_rag_context': 'contexte structuré de la base documentaire', 'res_intelligence': 'événements stratégiques et liens inter-domaines (Intelligence Engine)',
    'res_pattern': 'précédents causaux validés (Pattern Engine)',
}

_EN: Dict[str, str] = {
    'type_economique-strategique': 'Economic & strategic analysis',
    'type_geopolitique-securite': 'Geopolitical & security analysis',
    'type_economique': 'Economic analysis',
    'type_geopolitique': 'Geopolitical analysis',
    'type_securite': 'Security analysis',
    'type_synthese': 'Strategic synthesis',
    'type_oracle': 'Oracle prospective analysis',
    'type_default': 'Analysis report',
    'brand': 'GEOPOL Analytics',
    'brand_tagline': 'Strategic watch and geopolitical tools',
    'edition': 'Edition of {date}',
    'data_as_of': 'Data as of {ts} UTC',
    'generated_at': 'Generated {ts}',
    'degraded_title': 'Degraded mode — automatic analysis unavailable',
    'degraded_text': 'Charts and data are up to date; the analysis text could not be produced ({error}).',
    'meta_corpus': '{n} articles read (of {pool} in the {hours} h window)',
    'meta_cited': '{n} sources cited',
    'meta_cited_one': '1 source cited',
    'meta_rag': '{n} knowledge-base documents',
    'meta_rag_one': '1 knowledge-base document',
    'meta_window': 'Window: {hours} h',
    'kpi_fear_greed': 'Fear & Greed', 'kpi_vix': 'VIX', 'kpi_sp500': 'S&P 500', 'kpi_brent': 'Brent',
    'kpi_gold': 'Gold', 'kpi_cac40': 'CAC 40', 'kpi_articles': 'Articles read', 'kpi_cited': 'Sources cited',
    'kpi_negative': 'Negative share', 'kpi_causal': 'Causal chains',
    'kpi_unit_percent': '%',
    'takeaways': 'Key takeaways',
    'toc': 'Contents',
    'annex_sources': 'Annex — Sources cited',
    'annex_rag': 'Knowledge-base documents',
    'annex_uncited': 'Articles read but not cited ({n})',
    'annex_none': 'No source is cited in the text.',
    'annex_also': 'also carried by {sources}',
    'data_tag': 'Data', 'colon': ': ',
    'annex_data': 'Market and indicator data — snapshot of {ts} UTC (Yahoo Finance, FRED, platform indicators)',
    'lik_basis': 'Basis',
    'cc_title': 'Automatic citation check',
    'cc_summary': '{flagged} alert(s) out of {checked} checked sentences; {uncheckable} sentences cannot be checked (no name or figure).',
    'cc_note': ("An alert detector, not a verdict: every sentence that cites articles is compared with the title and extract the model "
                "received (figures, proper names, vocabulary). A translated name or a fact beyond the extract can trigger a false "
                "alert; an abstract statement cannot be checked. Nothing was removed from the report."),
    'cc_number_unsourced': 'Figure not found in the sources', 'cc_misattributed': 'Source probably mis-numbered',
    'cc_weak_support': 'Few elements found in the cited sources',
    'cc_no_overlap': 'Almost no words in common with the cited sources',
    'cc_fragile_only': 'Rests only on sources to be attributed (state media, partisan, opinion, social media, aggregator)',
    'cc_missing': 'Not found', 'cc_suggest': 'See instead', 'cc_refs': 'References',
    'dangling_note': '{n} reference(s) to non-existent sources were removed from the text.',
    'method': 'Methodology note',
    'method_scale': ('Likelihood scale — likely: converging signals across several independent sources; '
                     'plausible: signals present but partial or contested; unlikely: possible, few signals.'),
    'disclaimer': ('Analysis aid built from open sources. It is neither investment advice nor a certain forecast; '
                   'verify key facts in the cited sources.'),
    'filter_fallback': ('The theme filter kept no article: the corpus is made of the most recent articles, '
                        'without theme sorting.'),
    'method_omitted': ('Of {relevant} relevant articles, {omitted} could not be passed to the model (size limit or per-source '
                       'share): the selection favours relevance, freshness and balance between themes.'),
    'method_partial': 'Partial reading of the window: articles older than {oldest} UTC were not read.',
    'fig_prefix': 'Figure',
    'fig_fear_greed': 'Fear & Greed index', 'fig_indices': 'Indices and currencies', 'fig_commodities': 'Commodities',
    'fig_facteur_z': 'Z-factor — press / social-media divergence', 'fig_quant_lab': 'Quant Lab — summary',
    'fig_energy': 'Energy security (ESI index)', 'fig_sentiment_timeline': 'Press sentiment over time',
    'fig_sentiment_distribution': 'Sentiment breakdown', 'fig_theme_distribution': 'Breakdown by theme',
    'fig_commodities_evolution': 'Commodities — 3-month change (base 100)',
    'fig_market_indices': 'Stock indices — 3-month change (base 100)',
    'fig_satellite': 'Satellite observation — {place}',
    'col_index': 'Index', 'col_commodity': 'Commodity', 'col_level': 'Level', 'col_change': 'Change',
    'col_sector': 'Sector', 'col_z': 'Z divergence', 'col_interp': 'Interpretation',
    'vix_label': 'VIX (volatility)', 'vol_high': 'High', 'vol_mod': 'Moderate', 'vol_low': 'Low',
    'z_mean': 'Mean |Z|: {z}',
    'z_note': ('Z = (social sentiment − press sentiment) ÷ 20, each on 0-100 (3 days); Z > 0: social media more positive. '
               'Rescaled sentiment gap, not a statistical test: |Z| ≥ 1.2 = divergence (24-point gap), |Z| ≥ 2 = marked gap (40 points).'),
    'source': 'Source', 'source_yahoo': 'Yahoo Finance', 'source_yahoo_fred': 'Yahoo Finance / FRED',
    'snapshot_redis': 'GEOPOL real-time cache', 'coordinates': 'Coordinates',
    'signals_active': 'Active signals', 'transitions_next': 'Imminent transitions',
    'q_carry': 'Carry-trade pressure (CPI)', 'q_cascade': 'Crisis cascade index (CCI)',
    'q_corr': 'Dynamic correlations', 'q_regime': 'Market regime', 'q_logistics': 'Logistics stress (LSI)',
    'esi_title': 'Energy security index',
    'fg_extreme_fear': 'Extreme fear', 'fg_fear': 'Fear', 'fg_neutral': 'Neutral', 'fg_greed': 'Greed',
    'fg_extreme_greed': 'Extreme greed', 'fg_axis_left': 'Fear', 'fg_axis_right': 'Greed',
    'sent_positive': 'Positive', 'sent_neutral_positive': 'Neutral+', 'sent_neutral_negative': 'Neutral−',
    'sent_negative': 'Negative', 'sent_unscored': 'Not analysed',
    'chart_articles_per_day': 'Articles / day', 'chart_articles_per_6h': 'Articles / 6 h', 'chart_articles': 'Articles', 'chart_variation': 'Change (%)',
    'chart_total': 'TOTAL', 'chart_detail': 'Detail', 'chart_split': 'Breakdown', 'chart_other': 'Other',
    'chart_sentiment_col': 'Sentiment', 'chart_count_col': 'Articles', 'chart_pct_col': '%',
    'legend_sentiment_timeline': ('Source: sentiment analysis of press articles (RoBERTa model). Articles not yet '
                                  'analysed are not counted. Period: {period}.'),
    'legend_sentiment_distribution': 'Sentiment breakdown of {n} analysed articles (articles not yet analysed are excluded).',
    'legend_theme_distribution': 'Theme breakdown of {n} articles; each bar shows sentiment by theme.',
    'legend_commodities_evolution': 'Source: Yahoo Finance. 3-month change, base 100 at the start of the period.',
    'legend_market_indices': 'Source: Yahoo Finance. 3-month change, base 100 at the start of the period.',
    'period_range': '{a} to {b}',
    'causal_title': 'Causal chain', 'causal_cause': 'Cause', 'causal_effect': 'Consequence',
    'scen_summary': 'Scenario summary', 'scen_col_name': 'Scenario', 'scen_col_likelihood': 'Likelihood',
    'scen_col_horizon': 'Horizon', 'likelihood': 'Likelihood', 'horizon': 'Horizon',
    'lik_probable': 'likely', 'lik_plausible': 'plausible', 'lik_unlikely': 'unlikely',
    'sat_section': 'Satellite observations', 'sat_source': 'Source', 'sat_dnb': 'VIIRS — night lights',
    'sat_fc': 'VIIRS — false colour (M3-I3-M11)', 'sat_m11': 'VIIRS — false colour (M11-I2-I1)',
    'sat_day': 'images of the UTC day {day} (NASA GIBS)', 'sat_missing': 'Unavailable',
    'sat_none': 'No image available for the UTC day {day}',
    'sat_why_blank': 'no image of this area that day', 'sat_why_service_error': 'service error',
    'sat_why_http': 'the service answered {status}', 'sat_why_too_small': 'response too short to be an image',
    'sat_why_unreadable': 'unreadable image', 'sat_why_unreachable': 'GIBS unreachable',
    'hemi_n': 'N', 'hemi_s': 'S', 'hemi_e': 'E', 'hemi_w': 'W',
    'print': 'Print', 'pdf': 'Download PDF', 'back': 'Back', 'archive': 'Report archive',
    # Fear & Greed: component scores (first batch of 15 October 2026)
    'fg_comp_vix': 'VIX component score', 'fg_comp_momentum': 'Momentum (S&P 500) component score',
    'fg_comp_safe_haven': 'Safe-haven (gold) component score', 'fg_comp_breadth': 'Breadth (major indices) component score',
    'fg_comp_factor_z': 'Dissonance (Z-factor) component score',
    'fg_weight': 'weight {w}%',
    'fg_in_vix': 'VIX at {v}', 'fg_in_momentum': 'S&P 500 {v}', 'fg_in_safe_haven': 'gold {v}',
    'fg_in_breadth': '{up} of {n} indices up', 'fg_in_factor_z': 'mean |Z| {v}',
    'fg_note': ('Each component score runs from 0 (fear) to 100 (greed); it is not a market level: a low VIX gives a high volatility '
                'score.'),
    'fg_note_weights': 'The weights shown are those of the composite index.',
    'fg_coverage': 'Components available: {c}% of the total weight.',
    'z_st_marked': 'Marked gap (|Z| ≥ 2): {list}.',
    'z_st_div': ('No sector reaches the marked-gap threshold (|Z| ≥ 2). Largest gap observed: {name} ({z}) — divergence threshold '
                 '(|Z| ≥ 1.2) crossed, marked-gap threshold not reached.'),
    'z_st_none': ('No sector reaches the divergence threshold (|Z| ≥ 1.2). Largest gap observed: {name} ({z}) — thresholds not reached.'),
    'z_volumes': 'press: {r} articles · social: {s} posts',
    'z_read_social_strong': 'Social media markedly more positive than the press — possible retail euphoria',
    'z_read_social': 'Social media slightly more positive than the press',
    'z_read_aligned': 'Aligned narratives — no notable dissonance',
    'z_read_press': 'Social media slightly less positive than the press',
    'z_read_press_strong': 'Social media markedly less positive than the press — possible public scepticism',
    'zm_title': 'Z-factor — methodology',
    'zm_sector': ('The Z-factor table is the platform\'s sector version (Investo-Meter module). For each sector, GEOPOL computes over '
                  'the last three days the average sentiment of press articles and of social-media posts whose text contains the '
                  'sector keywords (sentiment score from −1 to +1, rescaled to 0-100), then Z = (social sentiment − press sentiment) ÷ 20. '
                  'Z > 0: social media are more positive than the press; Z < 0: less positive.'),
    'zm_scale': ('It is a rescaled sentiment gap, not a standard deviation nor a statistical test: |Z| ≥ 1.2 (a 24-point gap) marks a '
                 'divergence in the platform\'s sense, |Z| ≥ 2 (a 40-point gap) a marked gap. A sector with no article or no post is '
                 'not measured; sector membership rests on keywords, and sentiment is computed automatically.'),
    'zm_feed': ('The mean |Z| feeds the "dissonance" component score (15%) of the Fear & Greed index: the higher it is, the lower '
                'that score.'),
    'zm_global': ('The global Z-factor (V3.2), computed separately over all press and social media (6 h lag, Savitzky-Golay '
                  'smoothing, bootstrap validation), is described in the Methodology page, §3.2.'),
    'cr_label': 'Relation', 'cr_causal': 'documented causality', 'cr_precursor': 'precursor signal', 'cr_association': 'association',
    'cr_causal_tip': 'Mechanism described in the corpus sources.',
    'cr_precursor_tip': 'One phenomenon observed before the other, without a mechanism established by the sources.',
    'cr_association_tip': 'Concurrent movements; no causal link established.',
    'cf_label': 'Model confidence', 'cf_high': 'high', 'cf_medium': 'medium', 'cf_low': 'low',
    'cf_tip': 'Estimate declared by the model, not measured: it does not replace corroboration.',
    'cco_label': 'Corroboration', 'cco_n': '{n} distinct sources', 'cco_one': '1 source', 'cco_none': 'no source cited',
    'cco_fragile': 'sources to be attributed only', 'cco_of_which': '{k} to be attributed',
    'cco_tip': ('Computed by the system from the articles cited in the paragraph: number of distinct sources (publishers). '
                'State media, partisan outlets, opinion pieces, social media and aggregators are sources to be attributed: '
                'they do not count as corroboration.'),
    'cs_label': 'Sources',
    'ml_source': 'Source data', 'ml_derived': 'Derived analyses', 'ml_synth': 'Report synthesis',
    'ml_source_lead': 'What GEOPOL read or collected:',
    'ml_derived_lead': 'Results computed by GEOPOL from this data (listed only when they were used):',
    'ml_synth_lead': 'What the model did with these elements:',
    'ml_articles': ('{selected} press articles kept out of {pool} in the {hours} h window ({off_topic} off-topic discarded, '
                    '{duplicates} duplicates merged).'),
    'ml_articles_nowin': '{selected} press articles kept.',
    'ml_market': 'Market data captured at {ts} UTC: {list}.',
    'ml_rag': '{n} knowledge-base document(s) from GEOPOL (archives), passed to the model.',
    'ml_satellite': ('Satellite observations: {places}. Images inserted by the system; the model does not see them and does not '
                     'interpret them.'),
    'ml_figs': 'Figures produced by the system: {n} (the model does not receive their image).',
    'ml_figs_unread': ' Data not passed to the model: {unread}.',
    'ml_model': 'Model: {model}.', 'ml_model_fb': 'Model: {model} (fallback from {origin}).',
    'ml_sent': 'Text passed to the model: about {k} thousand characters.',
    'ml_retained': 'Kept in the report: {cited} articles cited out of {selected} read ({pct}%).',
    'ml_retained_data': ' {data} reference(s) to market data.',
    'ml_retained_chains': ' {chains} causal relation(s).',
    'ml_causal': ('Causal relations: the relation type and the confidence are declared by the model; corroboration is computed by '
                  'the system from the articles cited in the paragraph.'),
    'ml_qa': 'Automatic citation check: {flagged} alert(s) out of {checked} checked sentences (details in the web version).',
    'ml_unknown': 'The detail of the data passed to the model is not available for this report.',
    'res_indices': 'stock indices and currencies', 'res_commodities': 'commodities', 'res_vix': 'VIX',
    'res_macro_weo': 'IMF macroeconomic forecasts', 'res_macro_credit_gap': 'BIS credit gap',
    'res_macro_reer': 'BIS real effective exchange rates', 'res_macro_property': 'BIS property prices',
    'res_macro_credit_total': 'BIS total credit', 'res_energy_mix': 'G7 + Russia energy mix',
    'res_energy_france_realtime': 'French real-time power production', 'res_fear_greed_crypto': 'crypto Fear & Greed index',
    'res_fear_greed_market': 'market Fear & Greed index (composite)', 'res_facteur_z': 'global Z-factor (press / social dissonance)',
    'res_facteur_z_sectors': 'sector Z-factor', 'res_flux_risk': 'supply-chain risk scores',
    'res_energy_security': 'energy security index (ESI)', 'res_maslow_pyramid': 'sovereign Maslow pyramid',
    'res_carry_trade': 'carry-trade pressure (CPI)', 'res_cascade': 'crisis cascade index (CCI)',
    'res_correlations': 'dynamic correlations', 'res_regime': 'market regime', 'res_logistics': 'logistics stress (LSI)',
    'res_transit_volumes': 'maritime passage traffic', 'res_rss_maritime': 'maritime signals from the press',
    'res_game_theory': 'game theory (tension scenarios)', 'res_sentiment_stats': 'corpus sentiment statistics',
    'res_rag_context': 'structured knowledge-base context', 'res_intelligence': 'strategic events and cross-domain links (Intelligence Engine)',
    'res_pattern': 'validated causal precedents (Pattern Engine)',
}

# Noms d'affichage des matières premières par symbole Yahoo (le cliché de marché porte les noms français de la plateforme ;
# KE=F est le blé d'hiver de Kansas (HRW), pas du « blé dur »)
COMMODITY_NAMES = {
    'GC=F': ('Or', 'Gold'), 'SI=F': ('Argent', 'Silver'), 'PL=F': ('Platine', 'Platinum'), 'PA=F': ('Palladium', 'Palladium'),
    'HG=F': ('Cuivre', 'Copper'), 'CL=F': ('Pétrole WTI', 'WTI crude oil'), 'BZ=F': ('Pétrole Brent', 'Brent crude oil'),
    'NG=F': ('Gaz naturel', 'Natural gas'), 'URA': ('ETF Uranium', 'Uranium ETF'), 'LIT': ('ETF Lithium', 'Lithium ETF'),
    'REMX': ('ETF Terres rares', 'Rare earths ETF'), 'BATT': ('ETF Métaux des batteries', 'Battery metals ETF'),
    'COPX': ('ETF Mines de cuivre', 'Copper miners ETF'), 'ZW=F': ('Blé (CBOT)', 'Wheat (CBOT)'), 'ZC=F': ('Maïs', 'Corn'),
    'ZS=F': ('Soja', 'Soybeans'), 'ZO=F': ('Avoine', 'Oats'), 'KE=F': ("Blé d'hiver (Kansas)", 'Hard red winter wheat (Kansas)'),
    'ZM=F': ('Tourteau de soja', 'Soybean meal'), 'ZL=F': ('Huile de soja', 'Soybean oil'), 'CC=F': ('Cacao', 'Cocoa'),
    'KC=F': ('Café arabica', 'Arabica coffee'), 'CT=F': ('Coton', 'Cotton'), 'SB=F': ('Sucre n°11', 'Sugar No. 11'),
    'OJ=F': ("Jus d'orange", 'Orange juice'),
}

# Secteurs du Facteur Z (identifiants du module Investo-Meter)
Z_SECTORS = {
    'energy': ('Énergie', 'Energy'), 'metals': ('Métaux', 'Metals'), 'rare': ('Terres rares', 'Rare earths'),
    'semi': ('Semi-conducteurs', 'Semiconductors'), 'agri': ('Agriculture', 'Agriculture'), 'defense': ('Défense', 'Defence'),
    'tech': ('Technologie', 'Technology'), 'health': ('Santé', 'Health'),
}


def commodity_name(symbol: str, fallback: str, lang: str) -> str:
    names = COMMODITY_NAMES.get(symbol)
    return names[0 if (lang or 'en').lower()[:2] == 'fr' else 1] if names else fallback


def z_sector_name(sector_id: str, lang: str) -> str:
    names = Z_SECTORS.get(sector_id)
    return names[0 if (lang or 'en').lower()[:2] == 'fr' else 1] if names else sector_id


# Seuils du Facteur Z sectoriel (Investo-Meter : `diverge` à |z| ≥ 1,2 ; textes « léger » à |z| ≥ 0,5) et seuil d'« écart marqué »
# du rapport. z = (sentiment social − sentiment presse) / 20, sentiments sur 0-100 : 1,2 ↔ 24 points d'écart, 2 ↔ 40 points.
Z_SLIGHT, Z_DIVERGENCE, Z_MARKED = 0.5, 1.2, 2.0


def z_level(z: float) -> str:
    """'marked' | 'divergence' | 'slight' | 'aligned' d'après |z|."""
    az = abs(z)
    return 'marked' if az >= Z_MARKED else 'divergence' if az >= Z_DIVERGENCE else 'slight' if az >= Z_SLIGHT else 'aligned'


def z_reading(z: float, lang: str) -> str:
    """Lecture du Facteur Z sectoriel déduite du SIGNE de z, dans la langue du rapport : z = (social − presse) / 20, donc z < 0
    veut dire que les réseaux sont MOINS positifs que la presse. (Les textes `interp` d'Investo-Meter disaient l'inverse pour
    z < 0 jusqu'au 15 octobre 2026 ; le rapport ne s'y fie pas : les caches écrits avant la correction les portent encore.)"""
    L = labels(lang)
    level = z_level(z)
    if level == 'aligned':
        return L['z_read_aligned']
    side = 'social' if z > 0 else 'press'
    return L[f'z_read_{side}_strong' if level in ('marked', 'divergence') else f'z_read_{side}']


_BY_LANG = {'fr': _FR, 'en': _EN}


def labels(lang: str) -> Dict[str, str]:
    return _BY_LANG.get((lang or 'en').lower()[:2], _EN)


def report_type_label(report_type: str, lang: str) -> str:
    L = labels(lang)
    return L.get(f'type_{report_type}') or L['type_default']
