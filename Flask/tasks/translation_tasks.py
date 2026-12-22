"""
Tâche Celery — Traduction de rapports IA (FR → EN)
Chaînée automatiquement après chaque génération de rapport FR.
Utilise Gemini (chaîne « translation » de Flask/services/llm_routes) → fallback OpenRouter.
"""

import json
import logging
import os
import urllib.request
from datetime import datetime
from pathlib import Path

from Flask.celery_app import celery_app
from Flask.services import llm_usage

logger = logging.getLogger(__name__)

_LANG_NAMES = {'fr': 'French', 'en': 'English', 'es': 'Spanish', 'zh': 'Chinese', 'ru': 'Russian'}


def _get_translation_prompt(source_lang: str, target_lang: str) -> str:
    src_name = _LANG_NAMES.get(source_lang, source_lang)
    tgt_name = _LANG_NAMES.get(target_lang, target_lang)
    return (
        f"You are a professional translator specializing in geopolitical, economic, "
        f"and security analysis. Translate the following report from {src_name} to {tgt_name}.\n"
        "Rules:\n"
        "- Preserve ALL HTML/Markdown formatting exactly (tags, classes, attributes)\n"
        f"- Use professional, analytical {tgt_name} (intelligence/diplomatic register)\n"
        "- Translate domain-specific terms accurately (geopolitics, economics, cybersecurity)\n"
        "- Do NOT add, remove, or modify any content — translate only\n"
        "- Preserve proper nouns, acronyms, ticker symbols, and numerical values as-is\n"
        "- The output must be ONLY the translated HTML, nothing else"
    )



def protect_for_translation(html: str):
    """(texte à traduire, {repère: original}) : images base64 et blocs <style> remplacés par des repères que le modèle recopie."""
    import re
    placeholders = {}
    counter = [0]

    def keep(prefix):
        def repl(m):
            key = f'__{prefix}_{counter[0]}__'
            placeholders[key] = m.group(0)
            counter[0] += 1
            return key
        return repl

    text = re.sub(r'data:image/(?:png|jpe?g|gif);base64,[A-Za-z0-9+/=]+', keep('IMG_B64'), html)
    text = re.sub(r'<style\b[^>]*>[\s\S]*?</style>', keep('STYLE_BLOCK'), text)
    return text, placeholders


def restore_after_translation(translated: str, placeholders: dict, target_lang: str) -> str:
    """Réinjecte images et feuille de style ; l'attribut de langue du document suit la langue cible."""
    import re
    for key, original in placeholders.items():
        translated = translated.replace(key, original)
    return re.sub(r'(<article class="gp-report" lang=")[a-z]{2}(")', r'\g<1>' + target_lang + r'\g<2>', translated)


def _reports_dir() -> Path:
    return Path(__file__).parent.parent.parent / 'instance' / 'reports'


def _translate_with_gemini(html_content: str, source_lang: str = 'en', target_lang: str = 'fr') -> str:
    """Traduction par la chaîne « translation » de llm_routes : gemini-3.1-flash-lite d'abord, puis 3.5-flash-lite (quota de
    500/jour chacun ; le 3.5 est d'abord celui des rapports et du Trade-Bot). Gemma est exclu : une traduction dépasse ses
    16 000 jetons/min. 120 s par modèle, 240 s pour la chaîne : OpenRouter garde sa place sous la limite de 390 s de la tâche."""
    if not os.environ.get('GEMINI_API_KEY'):
        return ''
    from Flask.services import llm_routes

    prompt = _get_translation_prompt(source_lang, target_lang)
    tgt_name = _LANG_NAMES.get(target_lang, target_lang)
    try:
        translated, model = llm_routes.gemini_generate(
            'translation', prompt + f'\n\nTranslate this report to {tgt_name}:\n\n' + html_content,
            max_tokens=65536, temperature=0.2, timeout=120, total_timeout=240)
    except llm_routes.LLMRouteError as e:
        logger.warning("[TRANSLATE] Gemini indisponible (%s)", str(e)[:200])
        return ''
    if len(translated) > 100:
        logger.info("[TRANSLATE] Gemini OK (%s, %d chars)", model, len(translated))
        return translated
    logger.warning("[TRANSLATE] Gemini réponse trop courte (%s, %d chars)", model, len(translated))
    return ''


def _translate_with_openrouter(html_content: str, source_lang: str = 'en', target_lang: str = 'fr') -> str:
    """Traduction via OpenRouter (fallback)."""
    try:
        api_key = os.environ.get('OPENROUTER_API_KEY')
        if not api_key:
            return ''

        prompt = _get_translation_prompt(source_lang, target_lang)
        tgt_name = _LANG_NAMES.get(target_lang, target_lang)

        url = 'https://openrouter.ai/api/v1/chat/completions'
        body = json.dumps({
            'model': 'google/gemma-4-26b-a4b-it:free',
            'messages': [
                {'role': 'system', 'content': prompt},
                {'role': 'user', 'content': f'Translate this report to {tgt_name}:\n\n' + html_content},
            ],
            'max_tokens': 32768,
            'temperature': 0.2,
        }).encode()

        req = urllib.request.Request(url, data=body, headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
        })
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
        except Exception as e:
            llm_usage.record('openrouter', 'google/gemma-4-26b-a4b-it:free',
                             llm_usage.outcome_of(error=e, status=getattr(e, 'code', None)), origin='translation')
            raise
        llm_usage.record('openrouter', 'google/gemma-4-26b-a4b-it:free', 'ok', origin='translation')

        translated = data['choices'][0]['message']['content'].strip()
        if len(translated) > 100:
            logger.info("[TRANSLATE] OpenRouter OK (%d chars)", len(translated))
            return translated
        logger.warning("[TRANSLATE] OpenRouter réponse trop courte (%d chars)", len(translated))
        return ''
    except Exception as e:
        logger.warning("[TRANSLATE] OpenRouter échoué: %s", e)
        return ''


@celery_app.task(
    name='tasks.ia.translate_report',
    bind=True,
    queue='llm',
    max_retries=1,
    time_limit=420,       # 7 min hard limit (gros rapports + 65k tokens output)
    soft_time_limit=390,
)
def translate_report(self, domain: str, target_lang: str = 'en') -> dict:
    """
    Traduit le dernier rapport d'un domaine vers la langue cible.
    Tous les rapports sont générés en anglais natif (system prompt).
    Lit latest_{domain}.json (EN), traduit, sauve latest_{domain}_{lang}.json.

    Args:
        domain      : economique-strategique | geopolitique-securite | ...
        target_lang : fr | en (extensible)
    """
    # ── Dedup : empêcher 2 traductions du même domaine en parallèle ──
    import redis as _redis
    try:
        _r = _redis.Redis.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'))
        lock_key = f'lock:translate:{domain}:{target_lang}'
        if not _r.set(lock_key, '1', nx=True, ex=300):
            logger.warning("[TRANSLATE] Traduction %s→%s déjà en cours — skip", domain, target_lang)
            return {'success': False, 'error': 'Traduction déjà en cours (dedup)', 'skipped': True}
    except Exception:
        _r = None
        lock_key = None

    reports_dir = _reports_dir()
    src_file = reports_dir / f'latest_{domain}.json'

    if not src_file.exists():
        logger.warning("[TRANSLATE] Source %s introuvable", src_file)
        return {'success': False, 'error': 'Source report not found'}

    try:
        with open(str(src_file), 'r', encoding='utf-8') as f:
            src_data = json.load(f)
    except Exception as e:
        logger.error("[TRANSLATE] Lecture source échouée: %s", e)
        return {'success': False, 'error': str(e)}

    html_content = src_data.get('html') or src_data.get('html_content', '')
    if not html_content or len(html_content) < 50:
        logger.warning("[TRANSLATE] Rapport source vide ou trop court")
        return {'success': False, 'error': 'Source report empty'}

    # Séparer le texte des images base64 et de la feuille de style (inutiles ou trop volumineuses pour le LLM)
    text_only, placeholders = protect_for_translation(html_content)
    logger.info("[TRANSLATE] Traduction %s → %s (%d chars texte, %d images extraites)",
                domain, target_lang, len(text_only), len(placeholders))

    # All reports are generated in English — translate to target_lang
    source_lang = 'en'
    # Gemini (primary) → OpenRouter (fallback)
    translated = _translate_with_gemini(text_only, source_lang=source_lang, target_lang=target_lang)
    if not translated:
        translated = _translate_with_openrouter(text_only, source_lang=source_lang, target_lang=target_lang)

    if not translated:
        logger.error("[TRANSLATE] Échec traduction %s → %s (tous providers)", domain, target_lang)
        return {'success': False, 'error': 'All translation providers failed'}

    translated = restore_after_translation(translated, placeholders, target_lang)

    # Sauvegarder la version traduite
    dst_file = reports_dir / f'latest_{domain}_{target_lang}.json'
    out_data = dict(src_data)
    out_data['html'] = translated
    out_data['html_content'] = translated  # compatibilité lecture
    out_data['lang'] = target_lang
    out_data['archive_id'] = None          # la version traduite à la volée n'est pas archivée : ne pas pointer vers le rapport source
    out_data['translated_at'] = datetime.now().isoformat()

    try:
        with open(str(dst_file), 'w', encoding='utf-8') as f:
            json.dump(out_data, f, ensure_ascii=False)
        logger.info("[TRANSLATE] Rapport %s traduit → %s (%d → %d chars)",
                     domain, target_lang, len(html_content), len(translated))
    except Exception as e:
        logger.error("[TRANSLATE] Sauvegarde échouée: %s", e)
        return {'success': False, 'error': str(e)}

    return {
        'success': True,
        'domain': domain,
        'lang': target_lang,
        'src_chars': len(html_content),
        'dst_chars': len(translated),
    }
