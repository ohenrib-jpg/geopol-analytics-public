"""
agent.py — DS_Agent / EMMA Intelligence Platform

Agent principal qui interroge DeepSeek avec le contexte du projet.
Supporte désormais les flags --rag et --feed pour le Système Nerveux Proactif.

Usage:
    python agent.py fix the XSS bug                    # comportement original
    python agent.py --rag search for sanctions         # + contexte RAG FAISS2
    python agent.py --feed Middle East crisis           # fetch internet + inject + RAG + répond
"""

import sys
import logging
from typing import List, Dict, Any
from selector import select_files
from prompts import SYSTEM_PROMPT
from executor import apply
from llm_client import generate_response, LLMClient
from llm_config import PREFERENCES

# Phase 3 imports
try:
    from cross_analyzer import CrossAnalyzer, Insight
    from insights_store import InsightsStore
    PHASE3_AVAILABLE = True
except ImportError as e:
    logger.debug("[Phase3] Modules non disponibles: %s", e)
    PHASE3_AVAILABLE = False

logger = logging.getLogger(__name__)

# ── Parsing des flags ────────────────────────────────────────────────

def parse_args(args: list[str]) -> dict:
    """
    Parse les arguments CLI en séparant flags, provider/model options et prompt.

    Returns:
        {
            'flags': {'rag': bool, 'feed': bool, 'omega_sweep': bool, 'indicators': bool},
            'provider': str or None,
            'model': str or None,
            'prompt': str
        }
    """
    flags = {'rag': False, 'feed': False, 'omega_sweep': False, 'indicators': False, 'cross_analysis': False}
    provider = None
    model = None
    prompt_parts = []

    i = 0
    while i < len(args):
        arg = args[i]
        if arg == '--rag':
            flags['rag'] = True
        elif arg == '--feed':
            flags['feed'] = True
        elif arg == '--omega-sweep':
            flags['omega_sweep'] = True
        elif arg == '--indicators':
            flags['indicators'] = True
        elif arg == '--cross-analysis':
            flags['cross_analysis'] = True
        elif arg == '--provider':
            if i + 1 < len(args):
                provider = args[i + 1]
                i += 1
            else:
                logger.error("--provider nécessite un argument")
        elif arg == '--model':
            if i + 1 < len(args):
                model = args[i + 1]
                i += 1
            else:
                logger.error("--model nécessite un argument")
        elif arg.startswith('--'):
            # Ignorer les flags inconnus
            logger.debug(f"Flag inconnu ignoré: {arg}")
        else:
            prompt_parts.append(arg)
        i += 1

    return {
        'flags': flags,
        'provider': provider,
        'model': model,
        'prompt': ' '.join(prompt_parts)
    }


# ── Lecture des fichiers projet ──────────────────────────────────────

def read_files(paths: list[str]) -> str:
    """Lit les fichiers sélectionnés et les formate pour le prompt."""
    blocks = []
    for p in paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                blocks.append(f"\n### FILE: {p}\n{f.read()}")
        except Exception:
            pass
    return "\n".join(blocks)


# ── Enrichissement RAG ──────────────────────────────────────────────

def build_rag_context(query: str, domains: list[str] = None) -> str:
    """
    Construit un contexte RAG à partir d'une requête.

    Args:
        query:   texte de recherche
        domains: domaines FAISS2 à interroger

    Returns:
        Contexte texte formaté, ou chaîne vide si indisponible.
    """
    try:
        from rag_bridge import search_rag_domains
        result = search_rag_domains(query, domains=domains, top_k_each=3)
        if result['available'] and result['context_text']:
            logger.info('[RAG] %d chunks récupérés', len(result['chunks']))
            return f"\n\n=== CONTEXTE RAG (sources indexées EMMA) ===\n{result['context_text']}\n"
    except ImportError:
        logger.debug('[RAG] rag_bridge non disponible')
    except Exception as e:
        logger.debug('[RAG] Erreur: %s', e)

    return ""


# ── Fetch proactif ──────────────────────────────────────────────────

def run_proactive_fetch(query: str) -> str:
    """
    Exécute un fetch proactif : récupère des articles, les injecte,
    notifie le RAG, et retourne un résumé pour le prompt.

    Args:
        query: topic de recherche

    Returns:
        Résumé texte des articles injectés
    """
    try:
        from web_fetcher import fetch_topic
        from pipeline_injector import inject_articles, notify_rag_update

        logger.info('[FEED] Fetch proactif pour: "%s"', query[:60])

        # 1. Fetch
        articles = fetch_topic(query, max_gdelt=10, max_rss=10)
        logger.info('[FEED] %d articles récupérés', len(articles))

        if not articles:
            return "\n=== FETCH ACTIF ===\n(Aucun nouvel article trouvé)\n"

        # 2. Inject
        result = inject_articles(articles)
        logger.info('[FEED] %d injectés, %d doublons',
                     result['injected'], result['skipped'])

        # 3. Notify RAG
        notify_rag_update()

        # 4. Résumé pour le prompt
        lines = []
        for a in articles[:10]:
            source = a.get('source', '?')
            title  = a.get('title', '?')[:80]
            date   = a.get('pub_date', '?')[:19]
            lines.append(f"  [{source}] {date} — {title}")

        injected_summary = f"\n=== FETCH ACTIF ({result['injected']} nouveaux, {result['skipped']} doublons) ===\n"
        injected_summary += '\n'.join(lines)
        injected_summary += "\n"

        return injected_summary

    except ImportError as e:
        logger.debug('[FEED] Module manquant: %s', e)
        return "\n=== FETCH ACTIF ===\n(Modules non disponibles)\n"
    except Exception as e:
        logger.warning('[FEED] Erreur: %s', e)
        return f"\n=== FETCH ACTIF ===\n(Erreur: {e})\n"


# ── Omega Engine ─────────────────────────────────────────────────────

def build_omega_context(send_to_dashboard: bool = True) -> str:
    """
    Génère un rapport Omega + sources tactiques pour inclusion dans le prompt.
    Si send_to_dashboard est True, envoie également le rapport au dashboard.
    """
    try:
        from omega_reporter import generate_omega_report, send_report_to_dashboard
        report = generate_omega_report(force_sweep=True)
        logger.info('[OMEGA] Rapport généré: available=%s, report_text=%s',
                   report.get('available'),
                   'oui' if report.get('report_text') else 'non')
        # Envoi au dashboard si demandé et rapport disponible
        logger.debug('[OMEGA] Condition: send_to_dashboard=%s, available=%s, report_text_present=%s',
                    send_to_dashboard, report.get('available'), bool(report.get('report_text')))
        if send_to_dashboard and report.get('available') and report.get('report_text'):
            logger.debug('[OMEGA] Appel de send_report_to_dashboard')
            success = send_report_to_dashboard(report['report_text'])
            logger.debug('[OMEGA] send_report_to_dashboard a retourné: %s', success)
            if success:
                logger.info('[OMEGA] Rapport envoyé au dashboard')
            else:
                logger.debug('[OMEGA] Échec envoi rapport dashboard')
        if report['available']:
            return f"\n=== OMEGA SWEEP (direction {report['direction']}) ===\n{report['report_text']}\n"
        else:
            return f"\n=== OMEGA SWEEP (indisponible) ===\n{report['report_text']}\n"
    except ImportError:
        logger.info('[OMEGA] Module omega_reporter non disponible')
    except Exception as e:
        logger.info('[OMEGA] Erreur: %s', e)
        import traceback
        logger.info('[OMEGA] Traceback: %s', traceback.format_exc())
    return ""


# ── Indicateurs temps réel ───────────────────────────────────────────

def build_indicators_context() -> str:
    """
    Génère un snapshot des indicateurs temps réel et retourne un résumé texte.
    Sauvegarde également le snapshot JSON si configuré.
    """
    try:
        from indicators_client import IndicatorsClient
        from config import ENABLE_INDICATORS_SNAPSHOT

        logger.info('[INDICATORS] Récupération des indicateurs temps réel...')
        client = IndicatorsClient()
        snapshot = client.get_all()

        # Sauvegarde si configuré
        if ENABLE_INDICATORS_SNAPSHOT:
            saved_path = client.save_snapshot(snapshot)
            if saved_path:
                logger.info('[INDICATORS] Snapshot sauvegardé: %s', saved_path)

        # Génération résumé texte
        summary = client.format_summary(snapshot)
        logger.info('[INDICATORS] Résumé généré (%d lignes)', len(summary.split('\n')))
        return summary

    except ImportError:
        logger.info('[INDICATORS] Module indicators_client non disponible')
    except Exception as e:
        logger.info('[INDICATORS] Erreur: %s', e)
        import traceback
        logger.info('[INDICATORS] Traceback: %s', traceback.format_exc())
    return ""


# ── Analyse croisée ───────────────────────────────────────────────────

def build_cross_analysis_context(query: str) -> str:
    """
    Exécute l'analyse croisée RAG + indicateurs et retourne un résumé texte.

    Args:
        query: Requête principale pour recherche RAG.

    Returns:
        Section texte à injecter dans le prompt LLM, ou chaîne vide si erreur.
    """
    if not PHASE3_AVAILABLE:
        logger.warning('[CROSS] Modules cross_analyzer/insights_store non disponibles')
        return ""

    try:
        # 1. Récupérer les chunks RAG pertinents
        from rag_bridge import search_rag_domains
        rag_result = search_rag_domains(query, top_k_each=3)
        if not rag_result['available']:
            logger.warning('[CROSS] RAG indisponible, analyse croisée impossible')
            return ""
        rag_chunks = rag_result['chunks']
        logger.info('[CROSS] %d chunks RAG récupérés', len(rag_chunks))

        # 2. Récupérer le snapshot des indicateurs
        from indicators_client import IndicatorsClient
        indicators_client = IndicatorsClient()
        indicators_snapshot = indicators_client.get_all()
        logger.info('[CROSS] Snapshot indicateurs récupéré (domaines: %s)', list(indicators_snapshot.keys()))

        # 3. Lancer l'analyse croisée
        analyzer = CrossAnalyzer()
        insights = analyzer.analyze(rag_chunks, indicators_snapshot)
        logger.info('[CROSS] %d insights détectés', len(insights))

        # 4. Sauvegarder les insights (si configuré)
        try:
            from config import ENABLE_INSIGHTS_STORE, INSIGHTS_DB_PATH
            if ENABLE_INSIGHTS_STORE:
                store = InsightsStore(db_path=INSIGHTS_DB_PATH, auto_migrate=False)
                if insights:
                    inserted = store.insert_many(insights)
                    logger.info('[CROSS] %d insights sauvegardés dans DB', inserted)
                store.close()
        except Exception as e:
            logger.debug('[CROSS] Sauvegarde insights échouée: %s', e)

        # 5. Formater le résumé texte
        return _format_cross_analysis_summary(insights, analyzer.get_stats())

    except Exception as e:
        logger.error('[CROSS] Erreur lors de l\'analyse croisée: %s', e)
        import traceback
        logger.debug('[CROSS] Traceback: %s', traceback.format_exc())
        return ""


def _format_cross_analysis_summary(insights: List[Insight], stats: Dict[str, Any]) -> str:
    """
    Formate une liste d'insights en texte lisible pour injection dans le prompt.

    Args:
        insights: Liste d'Insight triés par confiance.
        stats: Statistiques du CrossAnalyzer (optionnel).

    Returns:
        Chaîne formatée (section ANALYSE CROISÉE).
    """
    if not insights:
        return "=== ANALYSE CROISÉE RAG + INDICATEURS ===\n(Aucun insight significatif détecté)\n=== FIN ANALYSE CROISÉE ==="

    lines = ["=== ANALYSE CROISÉE RAG + INDICATEURS ==="]
    lines.append(f"Insights détectés: {len(insights)} (confiance ≥ 0.6)")
    lines.append("")  # Ligne vide

    # Limiter aux top N insights (configurable via CROSS_ANALYSIS_MAX_INSIGHTS,Default 10)
    try:
        from config import CROSS_ANALYSIS_MAX_INSIGHTS
        max_insights = CROSS_ANALYSIS_MAX_INSIGHTS
    except:
        max_insights = 10

    for i, insight in enumerate(insights[:max_insights], 1):
        lines.append(f"{i}. [{insight.type.upper()}] {insight.topic} (conf: {insight.confidence:.2f})")
        lines.append(f"   {insight.description}")
        # Ajouter 1–2 extraits RAG si disponibles
        if insight.rag_excerpts:
            lines.append("   Extraits:")
            for excerpt in insight.rag_excerpts[:2]:
                lines.append(f"     • {excerpt[:100]}...")
        lines.append("")  # Ligne vide entre insights

    # Ajouter recommandations basées sur les types détectés
    lines.append("RECOMMANDATIONS:")
    high_priority = any(i.type in ['undercovered', 'corroboration'] and i.confidence > 0.8 for i in insights)
    if high_priority:
        lines.append("- Sujets prioritaires à surveiller (confiance élevée)")
    else:
        lines.append("- Aucune alerte critique, poursuivre monitoring")

    lines.append("=== FIN ANALYSE CROISÉE ===")
    return "\n".join(lines)


# ── Main ─────────────────────────────────────────────────────────────

def main():
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    # Parsing des arguments
    parsed = parse_args(sys.argv[1:])
    flags  = parsed['flags']
    prompt = parsed['prompt']

    if not prompt:
        print("Usage: python agent.py [--rag] [--feed] [--omega-sweep] [--indicators] [--cross-analysis] < demande >")
        print("  --rag             Ajoute le contexte RAG FAISS2 au prompt")
        print("  --feed            Fetch internet + injecte + RAG + repond")
        print("  --omega-sweep     Integre un sweep Omega + rapport tactique")
        print("  --indicators      Ajoute les indicateurs temps reel (economique, geopolitique, social, flux, thematique)")
        print("  --cross-analysis  Effectue une analyse croisée RAG + indicateurs et insère les insights dans le prompt")
        exit(1)

    # Sélection des fichiers (inchangé)
    targets = select_files(prompt)
    context = read_files(targets)

    # Enrichissements optionnels
    rag_context       = ""
    feed_context      = ""
    omega_context     = ""
    indicators_context = ""
    cross_analysis_context = ""

    if flags['rag'] or flags['feed']:
        # Récupération du contexte RAG
        rag_context = build_rag_context(prompt)

    if flags['feed']:
        # Fetch proactif + injection
        feed_context = run_proactive_fetch(prompt)

    if flags['omega_sweep']:
        # Rapport Omega + sources tactiques
        omega_context = build_omega_context()

    if flags['indicators']:
        # Indicateurs temps réel
        indicators_context = build_indicators_context()

    if flags['cross_analysis']:
        # Analyse croisée RAG + indicateurs (nécessite --indicators et/ou --rag)
        # On passe le prompt comme query pour la recherche RAG
        cross_analysis_context = build_cross_analysis_context(prompt)
        # S'assurer que RAG et indicators sont activés pour avoir des données
        if not flags['rag']:
            logger.warning('[CROSS] --cross-analysis recommandé avec --rag pour de meilleurs résultats')
        if not flags['indicators']:
            logger.warning('[CROSS] --cross-analysis recommandé avec --indicators pour l\'analyse complète')

    # Construction du prompt enrichi
    parts = ["CONTEXTE PROJET :", context]

    if feed_context:
        parts.append(feed_context)

    if rag_context:
        parts.append(rag_context)

    if indicators_context:
        parts.append(indicators_context)

    if cross_analysis_context:
        parts.append(cross_analysis_context)

    parts.append(f"DEMANDE :\n{prompt}")

    user_content = "\n".join(parts)

    # Appel LLM via client unifié (multi-provider)
    provider = parsed.get('provider') or PREFERENCES.get('default_provider')
    model = parsed.get('model') or PREFERENCES.get('default_model')

    logger.info(f'[LLM] Utilisation provider={provider}, model={model or "(default)"}')
    response = generate_response(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_content,
        provider=provider,
        model=model
    )

    if response is None:
        print("[ERROR] Échec de génération LLM")
        exit(1)

    print(response)

    with open("last_response.txt", "w", encoding="utf-8") as f:
        f.write(response)

    apply(response)


if __name__ == '__main__':
    main()
