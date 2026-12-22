"""
Concentration Interpreter — Index Concentration Risk (HHI, Top-N Dominance)
Scrape Slickcharts (via cloudscraper pour contourner Cloudflare challenge)
pour les poids des composantes S&P 500 / Nasdaq 100.
Fallback sur cache Redis si scraping échoue.
Génère un score CRI (Concentration Risk Index) 0-100.
"""

import logging
import json
import cloudscraper
from bs4 import BeautifulSoup
from datetime import datetime

logger = logging.getLogger(__name__)

SLICKCHARTS_INDICES = {
    'sp500': 'https://www.slickcharts.com/sp500',
    'nasdaq100': 'https://www.slickcharts.com/nasdaq100',
}


def scrape_index_weights(index_code: str, timeout: int = 30) -> list:
    """Scrape les poids d'un indice depuis Slickcharts via cloudscraper.
    Contourne le challenge Cloudflare automatiquement.
    Fallback sur cache Redis si scraping échoue.
    Retourne une liste de dicts {rank, ticker, name, weight_pct}.
    """
    url = SLICKCHARTS_INDICES.get(index_code)
    if not url:
        raise ValueError(f'Index inconnu: {index_code}')

    try:
        scraper = cloudscraper.create_scraper(
            browser={'browser': 'chrome', 'platform': 'linux', 'desktop': True}
        )

        resp = scraper.get(url, timeout=timeout)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, 'html.parser')
        table = soup.find('table')
        if table is None:
            raise RuntimeError(f'Table non trouvée pour {index_code} — structure HTML changée ?')

        rows = table.find_all('tr')[1:]  # skip header
        data = []
        for row in rows:
            cols = [c.get_text(strip=True) for c in row.find_all('td')]
            if len(cols) < 4:
                continue
            try:
                rank = int(cols[0])
                name = cols[1]
                ticker = cols[2].strip()
                weight = float(cols[3].replace('%', '').replace(',', ''))
                data.append({
                    'rank': rank,
                    'ticker': ticker,
                    'name': name,
                    'weight_pct': weight,
                })
            except (ValueError, IndexError):
                continue

        # Validation : somme des poids ~100%
        total = sum(d['weight_pct'] for d in data)
        if not (90.0 <= total <= 110.0):
            logger.warning('[CONCENTRATION] Somme poids %s = %.1f%% (attendu ~100%%)',
                           index_code, total)

        if data:
            # Sauvegarder en cache pour fallback futur
            _save_components_cache(index_code, data)

        return data

    except Exception as e:
        logger.warning('[CONCENTRATION] Scrape %s échoué: %s — tentative cache Redis', index_code, e)
        cached = _get_cached_components(index_code)
        if cached:
            return cached
        raise


def _get_cached_components(index_code: str) -> list:
    """Récupère les composantes depuis le dernier cache Redis valide."""
    try:
        import redis as _redis
        r = _redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
        cached = r.get(f'economic:concentration:components:{index_code}')
        if cached:
            data = json.loads(cached)
            logger.info('[CONCENTRATION] Fallback cache Redis %s: %d composantes', index_code, len(data))
            return data
    except Exception as e:
        logger.warning('[CONCENTRATION] Cache Redis %s indisponible: %s', index_code, e)
    return []


def _save_components_cache(index_code: str, components: list):
    """Sauvegarde les composantes dans Redis pour fallback futur (TTL 7 jours)."""
    try:
        import redis as _redis
        r = _redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
        r.setex(
            f'economic:concentration:components:{index_code}',
            86400 * 7,
            json.dumps(components),
        )
    except Exception:
        pass


def compute_hhi(weights: list) -> float:
    """Herfindahl-Hirschman Index sur les poids (en %)."""
    return sum((w / 100.0) ** 2 for w in weights)


def compute_concentration_metrics(components: list) -> dict:
    """Calcule HHI et dominance top-N à partir des composantes."""
    sorted_comps = sorted(components, key=lambda c: c['rank'])
    weights = [c['weight_pct'] for c in sorted_comps]

    top1 = sum(weights[:1])
    top5 = sum(weights[:5])
    top10 = sum(weights[:10])

    return {
        'hhi_total': round(compute_hhi(weights), 6),
        'hhi_top10': round(compute_hhi(weights[:10]), 6),
        'hhi_top5': round(compute_hhi(weights[:5]), 6),
        'weight_top1': round(top1, 2),
        'weight_top5': round(top5, 2),
        'weight_top10': round(top10, 2),
        'component_count': len(weights),
        'top5_names': [c['ticker'] for c in sorted_comps[:5]],
    }


class ConcentrationInterpreter:
    """Interprète la concentration de multiples indices et génère des signaux."""

    # Seuils HHI (S&P 500 normal ~0.01-0.02, Nasdaq 100 ~0.03-0.06)
    SIGNAL_TYPES = {
        'EXTREME_CONCENTRATION': {'severity': 'critical', 'badge': 'CONCENTRATION EXTREME'},
        'HIGH_CONCENTRATION': {'severity': 'high', 'badge': 'CONCENTRATION ELEVEE'},
        'TOP5_DOMINANCE': {'severity': 'high', 'badge': 'DOMINANCE TOP-5'},
        'TOP10_HEAVY': {'severity': 'medium', 'badge': 'TOP-10 SURPONDERE'},
        'MEGA_CAP_LEADER': {'severity': 'medium', 'badge': 'MEGA-CAP LEADER'},
        'CROSS_INDEX_DIVERGENCE': {'severity': 'medium', 'badge': 'DIVERGENCE INTER-INDICES'},
        'CONCENTRATION_RISING': {'severity': 'medium', 'badge': 'CONCENTRATION EN HAUSSE'},
    }

    def analyze(self, indices_data: dict, previous: dict = None) -> dict:
        """
        Analyse les données de concentration de plusieurs indices.

        Args:
            indices_data: {index_code: {metrics: {...}, top5: [...]}}
            previous: données précédentes pour détecter des tendances

        Returns:
            {signals: [...], indices: {...}, summary: str}
        """
        signals = []
        indices_summary = {}

        for idx_code, idx_data in indices_data.items():
            m = idx_data.get('metrics', {})
            if not m:
                continue

            indices_summary[idx_code] = m

            hhi = m.get('hhi_total', 0)
            top5_w = m.get('weight_top5', 0)
            top10_w = m.get('weight_top10', 0)
            top1_w = m.get('weight_top1', 0)

            # Seuils adaptés par indice
            is_broad = idx_code in ('sp500', 'r2000')  # indices larges
            hhi_extreme = 0.04 if is_broad else 0.10
            hhi_high = 0.025 if is_broad else 0.07
            top5_threshold = 25 if is_broad else 45
            top10_threshold = 35 if is_broad else 55

            # Signaux HHI
            if hhi >= hhi_extreme:
                signals.append({
                    'signal': 'EXTREME_CONCENTRATION',
                    **self.SIGNAL_TYPES['EXTREME_CONCENTRATION'],
                    'description': f'{idx_code.upper()}: HHI={hhi:.4f} — concentration extrême, '
                                   f'risque systémique si correction des leaders',
                    'index': idx_code,
                    'value': hhi,
                })
            elif hhi >= hhi_high:
                signals.append({
                    'signal': 'HIGH_CONCENTRATION',
                    **self.SIGNAL_TYPES['HIGH_CONCENTRATION'],
                    'description': f'{idx_code.upper()}: HHI={hhi:.4f} — concentration élevée',
                    'index': idx_code,
                    'value': hhi,
                })

            # Signaux Top-N
            if top5_w >= top5_threshold:
                signals.append({
                    'signal': 'TOP5_DOMINANCE',
                    **self.SIGNAL_TYPES['TOP5_DOMINANCE'],
                    'description': f'{idx_code.upper()}: Top-5 = {top5_w:.1f}% '
                                   f'({", ".join(m.get("top5_names", []))})',
                    'index': idx_code,
                    'value': top5_w,
                })

            if top10_w >= top10_threshold:
                signals.append({
                    'signal': 'TOP10_HEAVY',
                    **self.SIGNAL_TYPES['TOP10_HEAVY'],
                    'description': f'{idx_code.upper()}: Top-10 = {top10_w:.1f}% de l\'indice',
                    'index': idx_code,
                    'value': top10_w,
                })

            if top1_w >= (8 if is_broad else 15):
                signals.append({
                    'signal': 'MEGA_CAP_LEADER',
                    **self.SIGNAL_TYPES['MEGA_CAP_LEADER'],
                    'description': f'{idx_code.upper()}: #{1} ({m.get("top5_names", ["?"])[0]}) '
                                   f'= {top1_w:.1f}% — fragilité single-stock',
                    'index': idx_code,
                    'value': top1_w,
                })

        # Divergence cross-index (SP500 vs Nasdaq100)
        sp = indices_summary.get('sp500', {})
        ndx = indices_summary.get('nasdaq100', {})
        if sp and ndx:
            sp_hhi = sp.get('hhi_total', 0)
            ndx_hhi = ndx.get('hhi_total', 0)
            ratio = ndx_hhi / max(sp_hhi, 0.001)
            if ratio > 3.5:
                signals.append({
                    'signal': 'CROSS_INDEX_DIVERGENCE',
                    **self.SIGNAL_TYPES['CROSS_INDEX_DIVERGENCE'],
                    'description': f'Nasdaq HHI ({ndx_hhi:.4f}) = {ratio:.1f}× S&P HHI ({sp_hhi:.4f}) '
                                   f'— tech-concentration significative',
                    'value': ratio,
                })

        # Tendance vs previous
        if previous and isinstance(previous, dict):
            prev_indices = previous.get('indices', {})
            for idx_code, m in indices_summary.items():
                prev_m = prev_indices.get(idx_code, {})
                prev_hhi = prev_m.get('hhi_total', 0)
                cur_hhi = m.get('hhi_total', 0)
                if prev_hhi > 0 and cur_hhi > prev_hhi * 1.05:
                    signals.append({
                        'signal': 'CONCENTRATION_RISING',
                        **self.SIGNAL_TYPES['CONCENTRATION_RISING'],
                        'description': f'{idx_code.upper()}: HHI en hausse '
                                       f'{prev_hhi:.4f} → {cur_hhi:.4f} (+{((cur_hhi/prev_hhi)-1)*100:.1f}%)',
                        'index': idx_code,
                        'value': cur_hhi,
                    })

        return {
            'signals': signals,
            'indices': indices_summary,
            'summary': self.format_summary(indices_summary, signals),
        }

    def compute_concentration_score(self, indices_data: dict, signals: list) -> dict:
        """Calcule le CRI (Concentration Risk Index) 0-100."""
        sp = indices_data.get('sp500', {})
        ndx = indices_data.get('nasdaq100', {})

        # Composantes normalisées 0-100
        # SP500 HHI: 0.01 = sain, 0.04+ = critique → scale [0.01, 0.05] → [0, 100]
        sp_hhi = sp.get('hhi_total', 0)
        sp_hhi_norm = min(100, max(0, (sp_hhi - 0.01) / 0.04 * 100))

        # NDX HHI: 0.03 = sain, 0.12+ = critique → scale [0.03, 0.12] → [0, 100]
        ndx_hhi = ndx.get('hhi_total', 0)
        ndx_hhi_norm = min(100, max(0, (ndx_hhi - 0.03) / 0.09 * 100))

        # Top-5 dominance SP500: 15% = sain, 30%+ = critique
        sp_top5 = sp.get('weight_top5', 0)
        sp_top5_norm = min(100, max(0, (sp_top5 - 15) / 15 * 100))

        # Signal severity
        sev_map = {'critical': 30, 'high': 20, 'medium': 10, 'low': 5}
        sig_score = min(100, sum(sev_map.get(s.get('severity', 'low'), 5) for s in signals))

        components = {
            'sp_hhi': round(sp_hhi_norm, 1),
            'ndx_hhi': round(ndx_hhi_norm, 1),
            'sp_dominance': round(sp_top5_norm, 1),
            'signal_severity': round(sig_score, 1),
        }

        # Pondération
        score = (
            sp_hhi_norm * 0.30 +
            ndx_hhi_norm * 0.25 +
            sp_top5_norm * 0.25 +
            sig_score * 0.20
        )
        score = round(min(100, max(0, score)), 1)

        # Niveaux
        if score < 20:
            level = 'DIVERSIFIED'
        elif score < 40:
            level = 'MODERATE'
        elif score < 60:
            level = 'CONCENTRATED'
        elif score < 80:
            level = 'HIGH'
        else:
            level = 'EXTREME'

        return {
            'score': score,
            'level': level,
            'components': components,
        }

    def format_summary(self, indices: dict, signals: list) -> str:
        """Résumé textuel."""
        parts = []
        for idx, m in indices.items():
            hhi = m.get('hhi_total', 0)
            top5 = m.get('weight_top5', 0)
            top5_names = ', '.join(m.get('top5_names', [])[:3])
            parts.append(f"{idx.upper()}: HHI={hhi:.4f}, Top-5={top5:.1f}% ({top5_names})")

        sig_count = len(signals)
        crit = sum(1 for s in signals if s.get('severity') in ('critical', 'high'))
        if crit:
            parts.append(f'{sig_count} signaux dont {crit} critiques/élevés')
        elif sig_count:
            parts.append(f'{sig_count} signaux actifs')

        return '. '.join(parts)
