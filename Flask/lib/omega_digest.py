"""
Omega Digest — GEOPOL / EMMA Intelligence Platform
Génère un digest d'intelligence quotidien à partir des time-series 24h.
Top escalades, dé-escalades, divergences, brief LLM récapitulatif.
"""
import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


class OmegaDigestGenerator:
    """
    Agrège 24h de données Omega pour produire un digest quotidien.
    Peut être appelé :
    - depuis le scheduler auth (7h00 UTC)
    - via GET /api/omega/digest
    - depuis le DaemonAnalyzer
    """

    def __init__(self, app=None):
        self._app = app

    def init_app(self, app):
        self._app = app

    def generate(self, hours: int = 24) -> dict:
        """
        Génère un digest complet sur les N dernières heures.

        Returns:
            {
                'period_hours': int,
                'generated_at': str (ISO),
                'escalations': [...],     # top 5 hausses risk
                'de_escalations': [...],  # top 5 baisses risk
                'divergences': [...],     # métriques qui divergent du groupe
                'domain_summary': {...},  # résumé par domaine
                'risk_trend': str,        # 'WORSENING' | 'IMPROVING' | 'STABLE'
                'brief_llm': str | None,  # brief LLM si disponible
                'brief_fallback': str,    # brief programmatique (toujours présent)
                'html': str,              # version HTML pour email
            }
        """
        from .omega_memory import omega_memory
        from .omega_engine import NUMERIC_METRICS, COUNT_METRICS, DOMAIN_METRICS

        now = datetime.utcnow()
        generated_at = now.isoformat() + 'Z'

        # 1. Récupérer toutes les métriques time-series
        all_keys = [k for k, *_ in NUMERIC_METRICS] + [k for k, *_ in COUNT_METRICS]
        ts_data = omega_memory.get_timeseries_multi(all_keys, hours)

        # 2. Calculer les variations pour chaque métrique
        variations = []
        polarity_map = {}
        label_map = {}
        for k, label, _t, _s, pol in NUMERIC_METRICS:
            polarity_map[k] = pol
            label_map[k] = label
        for k, label, _t, pol in COUNT_METRICS:
            polarity_map[k] = pol
            label_map[k] = label

        for key in all_keys:
            points = ts_data.get(key, [])
            if len(points) < 2:
                continue
            first_val = points[0]['v']
            last_val = points[-1]['v']
            if first_val == 0:
                pct = 0.0
            else:
                pct = ((last_val - first_val) / abs(first_val)) * 100
            abs_change = last_val - first_val
            variations.append({
                'key': key,
                'label': label_map.get(key, key),
                'polarity': polarity_map.get(key, 'neutral'),
                'first': first_val,
                'last': last_val,
                'pct_change': round(pct, 2),
                'abs_change': round(abs_change, 2),
                'points_count': len(points),
            })

        # 3. Top escalades (risk metrics qui montent, ou asset qui descendent)
        escalations = []
        de_escalations = []
        for v in variations:
            pol = v['polarity']
            pct = v['pct_change']
            if pol == 'risk' and pct > 0:
                escalations.append(v)
            elif pol == 'risk' and pct < 0:
                de_escalations.append(v)
            elif pol == 'asset' and pct < 0:
                escalations.append(v)
            elif pol == 'asset' and pct > 0:
                de_escalations.append(v)

        escalations.sort(key=lambda x: abs(x['pct_change']), reverse=True)
        de_escalations.sort(key=lambda x: abs(x['pct_change']), reverse=True)

        # 4. Divergences : métriques du même domaine qui vont dans des directions opposées
        divergences = self._find_divergences(variations, DOMAIN_METRICS)

        # 5. Résumé par domaine
        domain_summary = {}
        domain_key_map = {}
        for domain, keys in DOMAIN_METRICS.items():
            for k in keys:
                domain_key_map[k] = domain

        for v in variations:
            d = domain_key_map.get(v['key'], 'other')
            if d not in domain_summary:
                domain_summary[d] = {'escalating': 0, 'de_escalating': 0, 'stable': 0, 'metrics': []}
            domain_summary[d]['metrics'].append(v['key'])
            if abs(v['pct_change']) < 1.0:
                domain_summary[d]['stable'] += 1
            elif v['pct_change'] > 0:
                domain_summary[d]['escalating'] += 1
            else:
                domain_summary[d]['de_escalating'] += 1

        # 6. Trend global
        esc_count = len(escalations)
        deesc_count = len(de_escalations)
        if esc_count > deesc_count + 2:
            risk_trend = 'WORSENING'
        elif deesc_count > esc_count + 2:
            risk_trend = 'IMPROVING'
        else:
            risk_trend = 'STABLE'

        # 7. Brief programmatique (toujours disponible)
        brief_fallback = self._build_programmatic_brief(
            escalations[:5], de_escalations[:5], divergences, risk_trend, hours
        )

        # 8. Brief LLM (si disponible)
        brief_llm = self._generate_llm_digest(
            escalations[:5], de_escalations[:5], divergences,
            domain_summary, risk_trend, hours
        )

        # 9. HTML pour email
        html = self._render_html(
            escalations[:5], de_escalations[:5], divergences,
            domain_summary, risk_trend, brief_llm or brief_fallback,
            hours, generated_at
        )

        # 10. Archiver dans archiviste_v4
        self._archive_digest(generated_at, brief_llm or brief_fallback, html)

        return {
            'period_hours': hours,
            'generated_at': generated_at,
            'escalations': escalations[:5],
            'de_escalations': de_escalations[:5],
            'divergences': divergences[:5],
            'domain_summary': domain_summary,
            'risk_trend': risk_trend,
            'brief_llm': brief_llm,
            'brief_fallback': brief_fallback,
            'html': html,
            'metrics_tracked': len(variations),
            'total_points': sum(v['points_count'] for v in variations),
        }

    # ── Divergences ──────────────────────────────────────────────────────────

    def _find_divergences(self, variations: list, domain_metrics: dict) -> list:
        """
        Identifie les métriques d'un même domaine qui évoluent
        dans des directions opposées (signal de déconnexion).
        """
        var_map = {v['key']: v for v in variations}
        divergences = []

        for domain, keys in domain_metrics.items():
            domain_vars = [var_map[k] for k in keys if k in var_map and abs(var_map[k]['pct_change']) > 1.0]
            if len(domain_vars) < 2:
                continue
            # Chercher des paires qui vont dans des directions opposées
            for i, a in enumerate(domain_vars):
                for b in domain_vars[i+1:]:
                    if (a['pct_change'] > 0) != (b['pct_change'] > 0):
                        score = abs(a['pct_change']) + abs(b['pct_change'])
                        divergences.append({
                            'domain': domain,
                            'metric_a': {'key': a['key'], 'label': a['label'], 'pct': a['pct_change']},
                            'metric_b': {'key': b['key'], 'label': b['label'], 'pct': b['pct_change']},
                            'score': round(score, 2),
                            'description': (
                                f"{a['label']} {a['pct_change']:+.1f}% vs "
                                f"{b['label']} {b['pct_change']:+.1f}% ({domain})"
                            ),
                        })

        divergences.sort(key=lambda x: x['score'], reverse=True)
        return divergences[:5]

    # ── Brief programmatique ─────────────────────────────────────────────────

    def _build_programmatic_brief(
        self, escalations, de_escalations, divergences, risk_trend, hours
    ) -> str:
        parts = [f"Digest OMEGA {hours}h — Tendance : {risk_trend}"]

        if escalations:
            esc_items = ', '.join(f"{e['label']} ({e['pct_change']:+.1f}%)" for e in escalations[:3])
            parts.append(f"Escalades : {esc_items}")

        if de_escalations:
            deesc_items = ', '.join(f"{d['label']} ({d['pct_change']:+.1f}%)" for d in de_escalations[:3])
            parts.append(f"Dé-escalades : {deesc_items}")

        if divergences:
            div_items = '; '.join(d['description'] for d in divergences[:2])
            parts.append(f"Divergences : {div_items}")

        return ' | '.join(parts)

    # ── Brief LLM ────────────────────────────────────────────────────────────

    def _generate_llm_digest(
        self, escalations, de_escalations, divergences,
        domain_summary, risk_trend, hours
    ) -> Optional[str]:
        """Génère un brief récapitulatif via LLM (OpenRouter)."""
        try:
            from Flask.services.remote_llm_service import RemoteLLMService
            llm = RemoteLLMService()
            if not llm.providers:
                return None
        except Exception:
            return None

        esc_text = '\n'.join(
            f"  - {e['label']}: {e['pct_change']:+.1f}% (de {e['first']:.1f} à {e['last']:.1f})"
            for e in escalations[:5]
        ) or '  Aucune escalade notable.'

        deesc_text = '\n'.join(
            f"  - {d['label']}: {d['pct_change']:+.1f}% (de {d['first']:.1f} à {d['last']:.1f})"
            for d in de_escalations[:5]
        ) or '  Aucune dé-escalade notable.'

        div_text = '\n'.join(
            f"  - {d['description']}" for d in divergences[:3]
        ) or '  Aucune divergence détectée.'

        dom_text = '\n'.join(
            f"  - {dom}: {info['escalating']} en hausse, {info['de_escalating']} en baisse, {info['stable']} stables"
            for dom, info in domain_summary.items()
        )

        system_prompt = (
            "Tu es EMMA, système d'intelligence géopolitique. "
            "Tu rédiges des digests quotidiens pour des analystes seniors. "
            "Style : concis, factuel, structuré. En français. "
            "Pas de disclaimers ni de formules de politesse."
        )

        user_prompt = f"""DIGEST QUOTIDIEN — {hours} dernières heures
Tendance globale : {risk_trend}

TOP ESCALADES (risques en hausse) :
{esc_text}

TOP DÉ-ESCALADES (risques en baisse) :
{deesc_text}

DIVERGENCES NOTABLES :
{div_text}

RÉSUMÉ PAR DOMAINE :
{dom_text}

---
Rédige un digest d'intelligence de 5 à 8 phrases.
Structure : (1) situation globale, (2) risques majeurs, (3) points d'attention, (4) perspective.
Format : texte brut, pas de markdown. Conclure par le niveau de vigilance."""

        try:
            result = llm.generate_structured(
                system_prompt, user_prompt,
                report_type='digest',
                temperature=0.4,
                max_tokens=800,
            )
            if result.get('success') and result.get('content'):
                content = result['content'].strip()
                if len(content) > 50:
                    return content
        except Exception as e:
            logger.warning('[OMEGA DIGEST] Erreur LLM: %s', e)

        return None

    # ── Rendu HTML (pour email) ──────────────────────────────────────────────

    def _render_html(
        self, escalations, de_escalations, divergences,
        domain_summary, risk_trend, brief_text, hours, generated_at
    ) -> str:
        """Génère le HTML du digest pour inclusion dans l'email quotidien."""
        trend_colors = {
            'WORSENING': '#ef4444', 'IMPROVING': '#22c55e', 'STABLE': '#60a5fa'
        }
        trend_color = trend_colors.get(risk_trend, '#60a5fa')
        trend_labels = {
            'WORSENING': 'EN DÉGRADATION', 'IMPROVING': 'EN AMÉLIORATION', 'STABLE': 'STABLE'
        }
        trend_label = trend_labels.get(risk_trend, risk_trend)

        # Section brief
        brief_html = brief_text.replace('\n', '<br>')

        # Section escalades
        esc_rows = ''
        for e in escalations[:5]:
            color = '#ef4444'
            esc_rows += (
                f'<tr><td style="color:#ddd;padding:4px 8px;">{e["label"]}</td>'
                f'<td style="color:{color};padding:4px 8px;text-align:right;font-weight:bold;">'
                f'{e["pct_change"]:+.1f}%</td></tr>'
            )

        # Section dé-escalades
        deesc_rows = ''
        for d in de_escalations[:5]:
            color = '#22c55e'
            deesc_rows += (
                f'<tr><td style="color:#ddd;padding:4px 8px;">{d["label"]}</td>'
                f'<td style="color:{color};padding:4px 8px;text-align:right;font-weight:bold;">'
                f'{d["pct_change"]:+.1f}%</td></tr>'
            )

        # Section divergences
        div_rows = ''
        for dv in divergences[:3]:
            div_rows += (
                f'<tr><td style="color:#fbbf24;padding:4px 8px;" colspan="2">'
                f'⚡ {dv["description"]}</td></tr>'
            )

        # Domaines
        dom_rows = ''
        for dom, info in domain_summary.items():
            esc_n = info['escalating']
            deesc_n = info['de_escalating']
            st_n = info['stable']
            dom_rows += (
                f'<tr><td style="color:#ddd;padding:4px 8px;text-transform:capitalize;">{dom}</td>'
                f'<td style="color:#ef4444;padding:4px 8px;text-align:center;">{esc_n}↑</td>'
                f'<td style="color:#22c55e;padding:4px 8px;text-align:center;">{deesc_n}↓</td>'
                f'<td style="color:#60a5fa;padding:4px 8px;text-align:center;">{st_n}→</td></tr>'
            )

        ts = generated_at[:16].replace('T', ' ')

        html = f"""
<div style="background:#0f172a;border:1px solid #334155;border-radius:8px;padding:20px;margin:16px 0;">
  <h3 style="color:{trend_color};margin:0 0 12px;">
    OMEGA DIGEST — {hours}h
    <span style="float:right;font-size:13px;color:#94a3b8;">{ts} UTC</span>
  </h3>
  <div style="background:#1e293b;border-left:4px solid {trend_color};padding:12px 16px;margin-bottom:16px;
              border-radius:0 4px 4px 0;color:#e2e8f0;font-size:14px;line-height:1.6;">
    <strong style="color:{trend_color};">Tendance : {trend_label}</strong><br>
    {brief_html}
  </div>
"""
        if esc_rows:
            html += f"""
  <h4 style="color:#ef4444;margin:12px 0 6px;">▲ Escalades</h4>
  <table style="width:100%;border-collapse:collapse;">{esc_rows}</table>
"""
        if deesc_rows:
            html += f"""
  <h4 style="color:#22c55e;margin:12px 0 6px;">▼ Dé-escalades</h4>
  <table style="width:100%;border-collapse:collapse;">{deesc_rows}</table>
"""
        if div_rows:
            html += f"""
  <h4 style="color:#fbbf24;margin:12px 0 6px;">⚡ Divergences</h4>
  <table style="width:100%;border-collapse:collapse;">{div_rows}</table>
"""
        if dom_rows:
            html += f"""
  <h4 style="color:#94a3b8;margin:12px 0 6px;">Domaines</h4>
  <table style="width:100%;border-collapse:collapse;">
    <tr style="color:#64748b;font-size:12px;">
      <th style="text-align:left;padding:4px 8px;">Domaine</th>
      <th style="text-align:center;padding:4px 8px;">↑</th>
      <th style="text-align:center;padding:4px 8px;">↓</th>
      <th style="text-align:center;padding:4px 8px;">→</th>
    </tr>
    {dom_rows}
  </table>
"""
        html += '</div>'
        return html

    # ── Archivage Archiviste V4 ──────────────────────────────────────────────

    def _archive_digest(self, generated_at: str, brief: str, html: str):
        """Sauvegarde le digest dans archiviste_v4.db pour recherche historique."""
        try:
            instance_path = None
            if self._app:
                instance_path = self._app.instance_path
            if not instance_path:
                return
            db_path = os.path.join(instance_path, 'archiviste_v4.db')
            if not os.path.exists(db_path):
                return

            conn = sqlite3.connect(db_path, timeout=5)
            try:
                # Créer la table si elle n'existe pas
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS omega_digests (
                        id          INTEGER PRIMARY KEY AUTOINCREMENT,
                        generated_at TEXT NOT NULL,
                        brief       TEXT NOT NULL,
                        html        TEXT,
                        created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute(
                    "INSERT INTO omega_digests (generated_at, brief, html) VALUES (?,?,?)",
                    (generated_at, brief, html)
                )
                conn.commit()
                logger.info('[OMEGA DIGEST] Archivé dans archiviste_v4.db')
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA DIGEST] Archivage échoué: %s', e)


# Singleton
omega_digest = OmegaDigestGenerator()
