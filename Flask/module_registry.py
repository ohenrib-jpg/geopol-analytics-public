"""
Registre des modules vitrine de GEOPOL Analytics.

Source de verite du compteur "Modules actifs" de la homepage (avant : 14 hardcode).
Chaque entree correspond a UN module de la navigation principale (templates/base.html).

METTRE A JOUR ce registre quand un module est ajoute/retire de la nav
(l'idee : le compteur doit refleter ce qu'un visiteur voit, pas le nombre de
repertoires internes Flask/modules/).

Utilise par :
  - Flask/tasks/snapshot_tasks.py  (_get_system_stats, snapshot homepage)
  - Flask/modules/core/routes.py   (fallback /api/system-stats)
  - diag_homepage_compteurs.py     (verification)
"""

MODULES_VITRINE = (
    "tableau-de-bord",
    "analyses-statistiques",
    "veille-reseaux-sociaux",
    "dashboard-osome",
    "centre-de-presse",
    "filtres-thematiques",
    "analyses-profondes",
    "cartographie",
    "imagerie-satellite",
    "le-bruit-des-ondes",
    "archiviste-comparatif",
    "indicateurs-economiques",
    "indicateurs-socio-economiques",
    "flux-strategiques",
    "securite-gouvernance",
    "gestion-des-themes",
    "configuration",
)

# Nombre de modules vitrine (lu par le snapshot + le fallback + le diag).
MODULE_COUNT = len(MODULES_VITRINE)
