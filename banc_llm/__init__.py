"""
Banc d'essai des modèles locaux (GGUF) du Trade-Bot et du chat OMEGA.

Rejoue sur le serveur les arbitrages réellement demandés par le moteur v2
(tradebot_recommendations.v2_evidence), avec le prompt, le contrôle (validate)
et l'évaluation à l'horizon (classify_outcome) de la production, pour chaque
modèle candidat ; pose aussi dix questions de chat OMEGA, jugées à l'aveugle.

Procédure : banc_llm/PROCEDURE.md
Lancement  : python -m banc_llm <commande>   (depuis le dossier de l'application)
"""
