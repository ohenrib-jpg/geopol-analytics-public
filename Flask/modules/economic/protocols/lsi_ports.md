# Composante « ports » de l'indice de stress logistique (LSI)

Décision Q26 de l'auteur, 11/12/2026 : « l'occupation des ports devrait aussi entrer dans le LSI, c'est même une
composante de premier ordre ». À l'origine, le module de logistique doit montrer les concentrations de transits de
marchandises sur les axes maritimes, par la variation des tonnages et l'occupation des zones à conteneurs.

Ce protocole est écrit et commité **avant tout calcul** : le 11/12/2026, aucune occupation de la méthode en cours
(`postes_reels_controles`, masques d'eau contrôlés, audit satellite § 37.13) n'existe encore. Il n'est pas ajusté
après lecture des premières valeurs. S'il doit l'être, c'est par une décision de l'auteur, datée, consignée au Journal
des méthodes et dans l'archive des observations.

## 1. Grandeur

Pour chaque port suivi (`port_occupancy.STRATEGIC_PORTS`), on retient l'écart de son occupation publiée à la moyenne
de ses passages précédents. Cet écart est calculé par le balayage des ports (`port_occupancy.apply_recent_estimates`,
champ `variation.points`) :
- la moyenne porte sur les quatre passages radar connus les plus récents du port lui-même, de moins de 90 jours ;
- il en faut au moins trois ;
- l'écart s'exprime en points d'occupation.

Un port entre dans le calcul seulement s'il remplit toutes ces conditions :
- son occupation est mesurée au radar (`method == 'sar'`) par la méthode en cours du moteur (`basis` égal à
  `port_engine.METHOD`) ;
- son écart existe ;
- sa capacité est sourcée (`capacity_teu`), comme dans l'indice d'activité portuaire.

Un port sans valeur (masque non validé, sans masque, sans passage) n'entre pas. Aucune valeur n'est mise à sa place.

## 2. Agrégation

D = Σ wᵢ·|dᵢ| / Σ wᵢ : moyenne des écarts absolus dᵢ, pondérée par la capacité wᵢ (EVP).

L'écart compte en valeur absolue, comme le BDI et les passages aux détroits dans le LSI. Un port qui se vide
(reroutage, chute de la demande) est une tension, comme un port qui s'engorge. Le sens de chaque écart est publié à
part (§ 5).

## 3. Échelle

Score = min(100, 4 × D) :
- 0 : chaque port est à sa normale (« fluide ») ;
- 6,25 points d'écart moyen donnent 25 (fin de « fluide ») ;
- 25 points donnent 100.

C'est la convention des autres composantes : 0 à la normale, saturation au-delà d'un écart fixé. Le bruit de la mesure
radar entre deux passages n'est pas connu : il donne au score un plancher au-dessus de 0. Il sera relevé après vingt
jours de mesures, sans changer l'échelle (voir l'en-tête).

## 4. Couverture

La composante est absente (None) si moins de 6 ports ont un écart, ou s'ils sont dans moins de 2 régions. Son poids
est alors réparti sur les composantes présentes, comme pour toute composante absente du LSI.

## 5. Signaux

Chaque port dont l'écart dépasse 15 points est publié :
- en hausse : `PORT_CONGESTION` ;
- en baisse : `PORT_SLACK`.

Le signal donne le port, l'écart et sa moyenne de référence. La composante publie aussi ses ports, ses régions et la
valeur de D.

## 6. Poids

La composante pèse 0,15. Les neuf autres composantes sont multipliées par 0,85 : leurs proportions entre elles ne
changent pas.

Le LSI est la moyenne pondérée des composantes présentes. Tant que la composante des ports est absente, il est donc
identique à ce qu'il serait sans elle. Seule la confiance affichée (part des composantes alimentées) se lit sur dix
composantes au lieu de neuf.

## 7. Oracle

L'Oracle a dans son domaine « approvisionnement » une composante « ports » (indice d'activité portuaire) et une
composante « LSI ». Dès que la composante des ports du LSI a une valeur, la composante « ports » de l'Oracle sort du
composite de son domaine (statut `in_lsi`) : les ports ne sont plus comptés deux fois. Son histoire propre continue
de s'apprendre.

La composante « fret » de l'Oracle (tension du fret) garde sa congestion. C'est l'écart d'occupation entre les ports
de la route du Cap et ceux de la route de Suez : une grandeur relative, qui recouvre en partie celle-ci. Ce
recouvrement est signalé, pas corrigé ici.

## 8. Trade-Bot

Le LSI n'entre plus dans la conviction du moteur v2 depuis la v2.5 (03/11/2026, `STRUCTURAL_LEVELS_IN_CONVICTION`) : il
y est publié en observation. Il entre en revanche dans l'Oracle (domaine « approvisionnement », poids 0,20), que
lisent les deux moteurs. La composante est donc une **bascule données**, datée à sa première valeur. Cette date se lit
dans l'historique du LSI (`economic:logistics_stress:history`, composantes de chaque relevé) et dans l'archive des
séries, et se consigne dans l'archive des observations ; elle touche les deux moteurs de la même façon.

*Correction du 11/12/2026, avant tout calcul* : la première rédaction de ce paragraphe disait le LSI « entrée de
conviction du moteur v2 », ce qui n'est plus vrai depuis la v2.5. Aucune règle de ce protocole n'en dépend.

## 9. Suites (hors de ce protocole)

- Axes maritimes : ports regroupés par route (Asie–Europe par Suez ou par le Cap, transpacifique, etc.), avec les
  passages AIS des détroits, pour montrer les concentrations de transits par axe.
- Encombrement des terre-pleins (zones à conteneurs) : indicateur exploratoire du plan, protocole à écrire avant tout
  calcul ; il entrera dans le LSI seulement après sa validation et une décision de l'auteur.
