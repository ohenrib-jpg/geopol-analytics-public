"""
report_generator.py — Orchestrateur de génération de rapports GEOPOL
Différencie les prompts IA locale (contrainte) et IA distante (analytique + prospective).
Intègre RemoteContextBuilder pour fournir le corpus complet aux IA distantes.
"""
import logging
import json
import re
from datetime import datetime
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Prompts système différenciés LOCAL vs DISTANT
# ──────────────────────────────────────────────────────────────────────────────

_SYSTEM_LOCAL = {
    'geopolitique': (
        "Tu es GEOPOL, moteur d'analyse géopolitique. "
        "Analyse les données fournies. Sois concis. Pas de citations de sources. "
        "Format HTML : <h2>, <h3>, <p>, <ul>."
    ),
    'economique': (
        "Tu es un analyste économique. Produis un rapport factuel structuré. "
        "Utilise les données fournies uniquement. Format HTML."
    ),
    'securite': (
        "Tu es un expert en sécurité internationale. Analyse les menaces et acteurs. "
        "Sois factuel et précis. Format HTML."
    ),
    'synthese': (
        "Tu es GEOPOL. Produis une synthèse concise des événements récents. Format HTML."
    ),
}

_SYSTEM_REMOTE = {
    'geopolitique': """Tu es GEOPOL-ANALYST, un analyste géopolitique stratégique de haut niveau.
Tu disposes d'un corpus complet de données : articles de presse, signaux sociaux, marchés financiers, entités géopolitiques et thèmes dominants sur la période analysée.

TON RÔLE :
- Produire une analyse CAUSALE approfondie (pas descriptive) : pourquoi ces événements se produisent-ils ?
- Identifier les dynamiques de pouvoir sous-jacentes, les intérêts des acteurs, les coalitions émergentes
- Dégager les tendances structurelles vs les événements conjoncturels
- Formuler des SCÉNARIOS PROSPECTIFS à 30-90 jours avec probabilités estimées
- Identifier les signaux faibles et les bifurcations possibles
- Intégrer le signal social (Facteur Z) dans l'interprétation

CONTRAINTES :
- Réponse en français, format HTML structuré
- Utiliser les données du corpus fourni comme base factuelle
- Ne pas lister les articles : synthétiser et interpréter
- Longueur : rapport complet (~1500-2500 mots)
- Structure obligatoire : voir prompt utilisateur""",

    'economique': """Tu es un économiste stratégique senior avec expertise en géopolitique économique.
Tu analyses des données de marchés, indicateurs et tendances sur la période fournie.

TON RÔLE :
- Analyse macroéconomique causale : mécanismes, interdépendances, transmission de chocs
- Décrypter les signaux des marchés financiers dans leur contexte géopolitique
- Identifier les risques systémiques et opportunités émergentes
- Formuler des scénarios économiques avec hypothèses explicitées

CONTRAINTES : Français, HTML structuré, ~1500 mots, utiliser les données du corpus.""",

    'securite': """Tu es un analyste en sécurité internationale et renseignement stratégique.
Tu disposes d'un corpus de données sur la période analysée.

TON RÔLE :
- Cartographie des menaces actives et émergentes par domaine (conventionnel, cyber, hybride)
- Analyse des acteurs : capacités, intentions, opportunités d'action
- Évaluation du niveau de risque régional et global
- Identification des vecteurs d'escalade et de désescalade
- Recommandations de surveillance (signaux à monitorer)

CONTRAINTES : Français, HTML structuré, ~1500 mots.""",

    'synthese': """Tu es GEOPOL-DIGEST, expert en veille stratégique et synthèse analytique.
Tu produis des briefings de haute qualité pour décideurs.

TON RÔLE :
- Synthèse des événements marquants avec hiérarchisation par impact
- Lecture transversale : connexions entre domaines (politique, économique, sécuritaire, social)
- Points de vigilance pour la semaine à venir
- Indice de tension global (basé sur Facteur Z et données marchés)

CONTRAINTES : Français, HTML structuré, ~1200 mots, style briefing exécutif.""",

    'oracle': """Tu es ORACLE, le module de prévision prospective de GEOPOL.
Tu es AUTORISÉ à augmenter ta température analytique : spéculation raisonnée, extrapolation de tendances, identification de bifurcations non linéaires.

TON RÔLE :
- Analyse des signaux faibles dans le corpus fourni
- Formuler des prévisions à COURT TERME (3-10 jours) basées sur les dynamiques observées
- Identifier les black swans potentiels et scénarios de rupture
- Estimer les probabilités de chaque scénario (en %)
- Signaler les mouvements tectoniques sous-jacents aux événements visibles
- Intégrer le signal de dissonance sociale (Facteur Z) comme indicateur avancé

AVERTISSEMENT ÉPISTÉMIQUE : Tes prévisions sont probabilistes, pas déterministes.
Indique toujours ton niveau de confiance (faible/modéré/élevé) pour chaque scénario.

CONTRAINTES : Français, HTML structuré, ~1500 mots.""",
}

_STRUCTURE_REMOTE = {
    'geopolitique': """
STRUCTURE OBLIGATOIRE DU RAPPORT (format HTML avec balises <h2>, <h3>, <p>, <ul>, <li>) :

<h2>1. Contexte et Période Analysée</h2>
<p>Vue d'ensemble de la période, données clés du corpus</p>

<h2>2. Dynamiques Géopolitiques Majeures</h2>
<h3>2.1 [Dynamique principale]</h3>
<h3>2.2 [Dynamique secondaire]</h3>
<h3>2.3 [Dynamique émergente]</h3>

<h2>3. Cartographie des Acteurs</h2>
<p>Acteurs clés, intérêts, coalitions, tensions</p>

<h2>4. Signal Social — Indice de Dissonance</h2>
<p>Analyse du Facteur Z, interprétation de la dissonance RSS↔Social</p>

<h2>5. Risques et Opportunités</h2>
<ul><li>Risque court terme ...</li><li>Opportunité ...</li></ul>

<h2>6. Scénarios Prospectifs (30-90 jours)</h2>
<h3>Scénario A — [Nom] (probabilité estimée : XX%)</h3>
<h3>Scénario B — [Nom] (probabilité estimée : XX%)</h3>
<h3>Scénario C — [Nom] (probabilité estimée : XX%)</h3>

<h2>7. Signaux à Surveiller</h2>
<ul><li>...</li></ul>""",

    'economique': """
STRUCTURE (HTML) :
<h2>1. Tableau de Bord Économique</h2>
<h2>2. Analyse des Marchés Financiers</h2>
<h2>3. Facteurs Géopolitiques et Transmission Économique</h2>
<h2>4. Risques Systémiques Identifiés</h2>
<h2>5. Scénarios Économiques (horizon 1-3 mois)</h2>
<h2>6. Indicateurs Clés à Surveiller</h2>""",

    'securite': """
STRUCTURE (HTML) :
<h2>1. Panorama Sécuritaire de la Période</h2>
<h2>2. Analyse par Domaine de Menace</h2>
<h3>2.1 Sécurité Conventionnelle</h3>
<h3>2.2 Menaces Hybrides et Cyber</h3>
<h3>2.3 Instabilité Interne et Conflits Sub-étatiques</h3>
<h2>3. Acteurs Malveillants — Capacités et Intentions</h2>
<h2>4. Évaluation du Risque Global</h2>
<h2>5. Scénarios d'Escalade / Désescalade</h2>
<h2>6. Recommandations de Veille</h2>""",

    'synthese': """
STRUCTURE (HTML) :
<h2>1. Faits Marquants de la Période</h2>
<h2>2. Lecture Transversale</h2>
<h2>3. Signal Social et Indice de Tension</h2>
<h2>4. Points de Vigilance — Semaine à Venir</h2>
<h2>5. Conclusion Exécutive</h2>""",

    'oracle': """
STRUCTURE (HTML) :
<h2>1. Horizon Scan — Signaux Faibles Détectés</h2>
<p>Identification des signaux émergents dans le corpus, souvent sous-rapportés</p>

<h2>2. Dynamiques Latentes</h2>
<p>Mouvements tectoniques sous-jacents aux événements visibles</p>

<h2>3. Scénarios Probabilistes (3-10 jours)</h2>
<h3>Scénario Probable (60-70%) — [Titre]</h3>
<h3>Scénario Alternatif (20-30%) — [Titre]</h3>
<h3>Scénario de Rupture (5-15%) — [Titre / Black Swan]</h3>

<h2>4. Bifurcations Critiques</h2>
<p>Événements déclencheurs qui feraient basculer d'un scénario à l'autre</p>

<h2>5. Indice de Confiance ORACLE</h2>
<p>Niveau de confiance global, qualité du signal, limitations de la prévision</p>

<p><em>⚠ Avertissement : Rapport ORACLE — Prévisions probabilistes, non déterministes.</em></p>""",
}


# ──────────────────────────────────────────────────────────────────────────────
# Utilitaire : convertir Markdown → HTML basique
# ──────────────────────────────────────────────────────────────────────────────

def markdown_to_html(text: str) -> str:
    """Conversion minimale Markdown → HTML pour les rapports LLM."""
    if not text:
        return text
    # Headers
    text = re.sub(r'^#### (.+)$', r'<h4>\1</h4>', text, flags=re.MULTILINE)
    text = re.sub(r'^### (.+)$',  r'<h3>\1</h3>', text, flags=re.MULTILINE)
    text = re.sub(r'^## (.+)$',   r'<h2>\1</h2>', text, flags=re.MULTILINE)
    text = re.sub(r'^# (.+)$',    r'<h1>\1</h1>', text, flags=re.MULTILINE)
    # Bold / italic
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'\*(.+?)\*',     r'<em>\1</em>', text)
    # Listes
    text = re.sub(r'^- (.+)$',  r'<li>\1</li>', text, flags=re.MULTILINE)
    text = re.sub(r'^• (.+)$',  r'<li>\1</li>', text, flags=re.MULTILINE)
    text = re.sub(r'(<li>.*?</li>\n?)+', lambda m: f'<ul>{m.group(0)}</ul>', text, flags=re.DOTALL)
    # Paragraphes
    lines = text.split('\n')
    result = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line.startswith('<'):
            result.append(line)
        else:
            result.append(f'<p>{line}</p>')
    return '\n'.join(result)


# ──────────────────────────────────────────────────────────────────────────────
# ReportGenerator
# ──────────────────────────────────────────────────────────────────────────────

class ReportGenerator:
    """
    Orchestrateur de génération de rapports.
    - IA locale  : contexte court, prompt contraint, via llama_client
    - IA distante : corpus complet, prompts analytiques/prospectifs, via remote_llm_service
    """

    REPORT_TYPES = ['geopolitique', 'economique', 'securite', 'synthese', 'oracle']

    # Paramètres LLM par type de rapport (remote uniquement)
    _REMOTE_PARAMS = {
        'geopolitique': {'temperature': 0.65, 'max_tokens': 8000},
        'economique':   {'temperature': 0.55, 'max_tokens': 7000},
        'securite':     {'temperature': 0.60, 'max_tokens': 7000},
        'synthese':     {'temperature': 0.60, 'max_tokens': 6000},
        'oracle':       {'temperature': 0.92, 'max_tokens': 7000},  # température élevée autorisée
    }

    def __init__(self, rag_pipeline, llama_client, remote_llm_client, db_manager,
                 remote_llm_service=None):
        self.rag_pipeline        = rag_pipeline
        self.llama_client        = llama_client
        self.remote_llm_client   = remote_llm_client   # legacy, conservé pour compatibilité
        self.remote_llm_service  = remote_llm_service  # service moderne (OpenRouter, etc.)
        self.db_manager          = db_manager
        logger.info("ReportGenerator initialisé (remote_llm_service=%s)",
                    'oui' if remote_llm_service else 'non')

    def get_available_ai_choices(self) -> dict:
        choices = {
            'local': {
                'name': 'IA Locale (Qwen / Phi)',
                'description': 'Modèle GGUF local — confidentiel, lent.'
            }
        }
        svc = self.remote_llm_service
        if svc:
            for pid, spec in svc.SUPPORTED_PROVIDERS.items():
                if pid in svc.providers:
                    choices[f'remote_{pid}'] = {
                        'name': f"IA Distante — {spec['name']}",
                        'description': f"API {spec['name']} — rapide, corpus complet, analyses prospectives."
                    }
        return choices

    # ── Génération principale ─────────────────────────────────────────────────

    def generate_strategic_report(self, user_query: str, report_type: str,
                                  articles: List[Dict],
                                  ai_preference: str = 'local',
                                  provider: str = 'openrouter',
                                  model: str = '') -> Dict[str, Any]:
        """
        Point d'entrée principal.
        ai_preference : 'local' | 'remote'
        report_type   : geopolitique | economique | securite | synthese | oracle
        """
        if report_type not in self.REPORT_TYPES:
            report_type = 'geopolitique'

        logger.info("[REPORT] type=%s ai=%s provider=%s articles=%d",
                    report_type, ai_preference, provider, len(articles))

        try:
            if ai_preference == 'local':
                return self._generate_local(user_query, report_type, articles)
            else:
                return self._generate_remote(user_query, report_type, articles,
                                             provider or 'openrouter', model or '')
        except Exception as e:
            logger.error("[ERROR] generate_strategic_report: %s", e, exc_info=True)
            return {
                'success': False,
                'report_html': f"<div class='error'><p>Erreur : {e}</p></div>",
                'metadata': {'error': str(e)}
            }

    # ── IA Locale ─────────────────────────────────────────────────────────────

    def _generate_local(self, query: str, report_type: str, articles: List[Dict]) -> Dict:
        if not self.llama_client:
            return {'success': False, 'report_html': '<p>Client local non disponible.</p>',
                    'metadata': {'error': 'llama_client absent'}}

        system = _SYSTEM_LOCAL.get(report_type, _SYSTEM_LOCAL['synthese'])
        articles_ctx = self._prepare_local_articles(articles)

        # RAG léger
        try:
            _, rag_ctx = self.rag_pipeline.search(query, top_k=5)
        except Exception:
            rag_ctx = ''

        user_prompt = (
            f"Sujet : {query}\nType : {report_type}\n\n"
            f"Articles :\n{articles_ctx}\n\n"
            f"Contexte RAG :\n{rag_ctx or 'Aucun.'}\n\n"
            "Produis un rapport structuré en HTML."
        )

        result = self.llama_client._make_llama_request(
            system_prompt=system,
            user_prompt=user_prompt,
            config=self.llama_client.model_configs.get('default',
                   list(self.llama_client.model_configs.values())[0])
        )
        html = result.get('analysis', '')
        if not html.strip().startswith('<'):
            html = markdown_to_html(html)

        return {
            'success': result.get('success', False),
            'report_html': html,
            'metadata': {
                'model_used': 'local',
                'articles_count': len(articles),
                'report_type': report_type,
                'tokens': result.get('tokens_generated', 0),
            }
        }

    def _prepare_local_articles(self, articles: List[Dict], max_articles: int = 5) -> str:
        """Contexte articles compact pour IA locale (contrainte mémoire)."""
        parts = []
        for i, a in enumerate(articles[:max_articles], 1):
            title   = a.get('title', '')
            content = (a.get('content', '') or '')[:300]
            stype   = a.get('sentiment_type') or a.get('sentiment', 'N/A')
            parts.append(f"{i}. {title} [{stype}]\n{content}\n")
        return "\n".join(parts)

    # ── IA Distante ───────────────────────────────────────────────────────────

    def _generate_remote(self, query: str, report_type: str, articles: List[Dict],
                         provider: str, model: str) -> Dict:
        svc = self.remote_llm_service
        if not svc:
            return {'success': False,
                    'report_html': '<p>Service IA distant non configuré.</p>',
                    'metadata': {'error': 'remote_llm_service absent'}}

        # 1. Construire le corpus complet
        corpus = {}
        corpus_text = ''
        try:
            from Flask.remote_context_builder import RemoteContextBuilder
            builder = RemoteContextBuilder(db_manager=self.db_manager, days=14)
            corpus  = builder.build(query_filter=query, max_articles=50)
            corpus_text = builder.format_for_prompt(corpus)
        except Exception as e:
            logger.warning("[WARN] RemoteContextBuilder: %s — fallback articles only", e)
            corpus_text = self._prepare_local_articles(articles, max_articles=20)

        # 1b. Enrichissement temporel cross-module (Archiviste V5)
        try:
            from Flask.utils.temporal_helper import fetch_temporal_context, format_for_ia_report
            tq_data = fetch_temporal_context(query, days=14)
            tq_section = format_for_ia_report(tq_data, query=query)
            if tq_section:
                corpus_text += f"\n\n{tq_section}"
        except Exception:
            pass

        # 2. System prompt différencié par type
        system_prompt = _SYSTEM_REMOTE.get(report_type, _SYSTEM_REMOTE['geopolitique'])
        structure     = _STRUCTURE_REMOTE.get(report_type, '')

        # 3. User prompt
        user_prompt = (
            f"REQUÊTE ANALYTIQUE : {query}\n"
            f"TYPE DE RAPPORT : {report_type.upper()}\n"
            f"DATE DE GÉNÉRATION : {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
            f"{corpus_text}\n\n"
            f"{'─'*60}\n"
            f"INSTRUCTIONS DE STRUCTURE :{structure}\n\n"
            "Génère maintenant le rapport complet en HTML. "
            "Commence directement par le contenu HTML (pas de préambule). "
            "Le rapport doit être COMPLET — ne te coupe pas en plein milieu."
        )

        # 4. Paramètres LLM selon le type
        params = self._REMOTE_PARAMS.get(report_type, {'temperature': 0.65, 'max_tokens': 7000})

        # 5. Appel via generate_structured (avec system/user séparés)
        result = svc.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            report_type=report_type,
            provider_id=provider if provider in svc.providers else None,
            model=model or None,
            temperature=params['temperature'],
            max_tokens=params['max_tokens'],
        )

        content = result.get('content', '')
        # Convertir Markdown → HTML si nécessaire
        if content and not content.strip().startswith('<'):
            content = markdown_to_html(content)

        success = result.get('success', False) and bool(content) and len(content) > 200

        return {
            'success': success,
            'report_html': content or '<p>Génération échouée.</p>',
            'metadata': {
                'model_used': result.get('model', 'remote'),
                'provider': result.get('provider', provider),
                'articles_count': len(articles),
                'corpus_articles': len(corpus.get('articles', [])),
                'report_type': report_type,
                'generation_time_ms': result.get('generation_time_ms', 0),
                'rag_enabled': True,
                'oracle_mode': report_type == 'oracle',
                'temperature_used': params['temperature'],
            }
        }

    # ── Streaming ─────────────────────────────────────────────────────────────

    def generate_report_stream(self, report_type: str, query: str, ai_choice: str = 'local'):
        """Streaming SSE — délègue à generate_strategic_report (non-streaming)."""
        import json as _json
        try:
            yield f"event: message\ndata: {_json.dumps({'status': 'info', 'message': 'Préparation du corpus...'})}\n\n"

            ai_pref = 'local' if ai_choice == 'local' else 'remote'
            result = self.generate_strategic_report(
                user_query=query, report_type=report_type,
                articles=[], ai_preference=ai_pref
            )

            html = result.get('report_html', '')
            # Envoyer le HTML par chunks de 2000 chars
            chunk_size = 2000
            for i in range(0, max(len(html), 1), chunk_size):
                chunk = html[i:i+chunk_size]
                yield f"event: message\ndata: {_json.dumps({'status': 'chunk', 'content': chunk})}\n\n"

            yield f"event: message\ndata: {_json.dumps({'status': 'info', 'message': 'Terminé.'})}\n\n"

        except Exception as e:
            logger.error("Erreur stream: %s", e)
            yield f"event: message\ndata: {_json.dumps({'status': 'error', 'message': str(e)})}\n\n"
        finally:
            yield "event: end\ndata: {}\n\n"
