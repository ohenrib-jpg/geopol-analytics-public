"""
Trade-Bot — Episode Tracker (Axe 3)

Regroupe les evaluations repetees d'un meme actif en episodes decisionnels.
Un episode = une sequence de decisions identiques (meme action, confiance
dans un delta de +/- CONFIDENCE_DELTA) pour un actif donne.

Quand l'action change ou que la confiance diverge trop, l'episode precedent
est ferme et un nouveau est ouvert.

Usage depuis tradebot_tasks.py :
    from Flask.modules.tradebot.episode_tracker import update_episode
    update_episode(db_manager, asset_id, action, confidence, tension,
                   watch_reason=watch_reason)
"""

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# Ecart de confiance max pour considerer que c'est le meme episode
CONFIDENCE_DELTA = 0.05


def update_episode(db_manager, asset_id, action, confidence, tension,
                   watch_reason=None):
    """Met a jour ou cree un episode decisionnel.

    Appele apres chaque INSERT dans tradebot_recommendations.
    """
    try:
        now = datetime.now(timezone.utc).isoformat()
        confidence = confidence or 0.0
        tension = tension or 0.0

        # Chercher le dernier episode ouvert pour cet actif
        rows = db_manager.execute_query("""
            SELECT id, action, confidence_last, n_evaluations,
                   confidence_first, confidence_min, confidence_max
            FROM tradebot_decision_episodes
            WHERE asset_id = %s AND is_open = TRUE
            ORDER BY last_seen DESC
            LIMIT 1
        """, (asset_id,))

        if rows:
            ep = rows[0]
            ep_id = ep[0] if isinstance(ep, (list, tuple)) else ep.get('id')
            ep_action = ep[1] if isinstance(ep, (list, tuple)) else ep.get('action')
            ep_conf_last = ep[2] if isinstance(ep, (list, tuple)) else ep.get('confidence_last', 0)
            ep_n = ep[3] if isinstance(ep, (list, tuple)) else ep.get('n_evaluations', 1)
            ep_conf_first = ep[4] if isinstance(ep, (list, tuple)) else ep.get('confidence_first', 0)
            ep_conf_min = ep[5] if isinstance(ep, (list, tuple)) else ep.get('confidence_min', 0)
            ep_conf_max = ep[6] if isinstance(ep, (list, tuple)) else ep.get('confidence_max', 0)

            ep_conf_last = ep_conf_last or 0.0
            ep_conf_first = ep_conf_first or 0.0
            ep_conf_min = ep_conf_min or 0.0
            ep_conf_max = ep_conf_max or 0.0

            same_action = (ep_action == action)
            conf_close = abs(confidence - ep_conf_last) <= CONFIDENCE_DELTA

            if same_action and conf_close:
                # Meme episode — mettre a jour
                new_n = ep_n + 1
                new_min = min(ep_conf_min, confidence)
                new_max = max(ep_conf_max, confidence)

                # Tendance : comparer first et last
                if confidence > ep_conf_first + 0.02:
                    trend = 'rising'
                elif confidence < ep_conf_first - 0.02:
                    trend = 'falling'
                else:
                    trend = 'stable'

                db_manager.execute_update("""
                    UPDATE tradebot_decision_episodes
                    SET last_seen = %s,
                        n_evaluations = %s,
                        confidence_last = %s,
                        confidence_min = %s,
                        confidence_max = %s,
                        confidence_trend = %s,
                        tension_last = %s,
                        watch_reason_dominant = COALESCE(%s, watch_reason_dominant)
                    WHERE id = %s
                """, (now, new_n, confidence, new_min, new_max,
                      trend, tension, watch_reason, ep_id))
                return
            else:
                # Action differente ou confiance divergente → fermer l'ancien
                db_manager.execute_update("""
                    UPDATE tradebot_decision_episodes
                    SET is_open = FALSE,
                        closed_by_action = %s,
                        closed_at = %s
                    WHERE id = %s
                """, (action, now, ep_id))

        # Ouvrir un nouvel episode
        db_manager.execute_update("""
            INSERT INTO tradebot_decision_episodes
                (asset_id, action, first_seen, last_seen, n_evaluations,
                 confidence_first, confidence_last, confidence_min, confidence_max,
                 confidence_trend, tension_first, tension_last,
                 watch_reason_dominant, is_open)
            VALUES (%s, %s, %s, %s, 1, %s, %s, %s, %s, 'stable', %s, %s, %s, TRUE)
        """, (asset_id, action, now, now,
              confidence, confidence, confidence, confidence,
              tension, tension, watch_reason))

    except Exception as e:
        logger.warning("[TRADEBOT] Episode tracking error: %s", e)
