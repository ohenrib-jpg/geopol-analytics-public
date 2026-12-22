"""
Chart Generator Service for GEOPOL Analytics.

Figures des rapports : graphiques matplotlib (PNG codés en base64) et blocs de données (voir report_blocks), au format du
document « papier » des rapports (report_theme) et dans la langue du rapport (report_labels).

Audit rapports (8 octobre 2026) : couleurs écrites pour un fond sombre non imprimé (A2), libellés français dans un rapport
anglais (A3), observations satellite en double et détectées par simple sous-chaîne (A4), extraction des blocs par expression
régulière (D3), matplotlib exigé même pour les blocs qui n'en ont pas besoin (D2). Ici : chaque figure est produite
individuellement (`generate_chart_blocks` → {identifiant: HTML}), le placement dans le texte relève de report_layout.
"""

import base64
import io
import logging
import re
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime, timedelta

try:
    from Flask.services import report_blocks
    from Flask.services.report_labels import labels
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services import report_blocks
    from services.report_labels import labels

logger = logging.getLogger(__name__)

AVAILABLE_CHARTS = {
    'sentiment_timeline': {
        'name': 'Evolution temporelle des sentiments',
        'group': 'Analyse RSS / Sentiments',
        'description': "Courbes d'evolution des 4 categories de sentiment au fil du temps"
    },
    'sentiment_distribution': {
        'name': 'Distribution des sentiments',
        'group': 'Analyse RSS / Sentiments',
        'description': 'Repartition en donut des sentiments sur la periode'
    },
    'theme_distribution': {
        'name': 'Repartition par theme',
        'group': 'Analyse RSS / Sentiments',
        'description': 'Barres empilees montrant les sentiments par theme'
    },
    'commodities_evolution': {
        'name': 'Commodities Evolution',
        'group': 'Economic Indicators',
        'description': "Gold, oil, gas and copper prices over 3 months"
    },
    'market_indices': {
        'name': 'Market Indices',
        'group': 'Economic Indicators',
        'description': 'S&P500, CAC40, Nikkei, DAX variation over 3 months'
    },
    # ── Graphiques basés sur le snapshot marché (Phase 2 rapports) ──
    'fear_greed_gauge': {
        'name': 'Fear & Greed Index',
        'group': 'Snapshot Marche',
        'description': 'Jauge composite Fear & Greed (VIX, momentum, safe haven, breadth, Facteur Z)',
        'snapshot': True,
    },
    'snapshot_indices': {
        'name': 'Market Indices (snapshot)',
        'group': 'Market Snapshot',
        'description': 'Major indices with price change',
        'snapshot': True,
    },
    'snapshot_commodities': {
        'name': 'Commodities (snapshot)',
        'group': 'Market Snapshot',
        'description': 'Commodity prices with change',
        'snapshot': True,
    },
    'facteur_z_table': {
        'name': 'Z-Factor by Sector',
        'group': 'Market Snapshot',
        'description': 'Press/social divergence by sector',
        'snapshot': True,
    },
    # ── Quant Lab (Phase 5 rapports) ──
    'quant_lab_summary': {
        'name': 'Quant Lab — Synthese',
        'group': 'Quant Lab',
        'description': 'Carry Trade CPI, Crisis Cascade CCI, Correlations, Market Regime',
        'snapshot': True,
    },
    'energy_stress_gauge': {
        'name': 'Indice ESI — Securite Energetique',
        'group': 'Quant Lab',
        'description': 'Jauges ESI G7+Russie',
        'snapshot': True,
    },
}


# Palette des graphiques matplotlib : lisible sur papier blanc (couleurs de sentiment sobres, encre bleu nuit)
SENT_CATS = ['positive', 'neutral_positive', 'neutral_negative', 'negative']
SENT_COLORS = ['#2e9e5b', '#4a8fd9', '#d9a400', '#d64533']
MPL_INK, MPL_MUTED, MPL_GRID, MPL_PAPER = '#14213d', '#5f6c7d', '#d9e0ea', '#ffffff'


class ChartGenerator:
    """Produit les figures d'un rapport, une par identifiant demandé."""

    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.ChartGenerator")

    # ------------------------------------------------------------------
    # Point d'entrée
    # ------------------------------------------------------------------

    def generate_chart_blocks(self, chart_ids: list, articles: list, date_from: str = None, date_to: str = None,
                              snapshot: dict = None, lang: str = 'en') -> 'OrderedDict[str, str]':
        """{identifiant: HTML de la figure} pour les graphiques demandés, dans l'ordre demandé. Un graphique sans donnée
        est absent du résultat (jamais un bloc vide). matplotlib n'est chargé que si un graphique en a besoin."""
        L = labels(lang)
        snapshot = snapshot or {}
        plt = mdates = None

        def need_mpl():
            nonlocal plt, mdates
            if plt is None:
                import matplotlib
                matplotlib.use('Agg')
                import matplotlib.pyplot as _plt
                import matplotlib.dates as _mdates
                plt, mdates = _plt, _mdates
            return plt, mdates

        dispatch = {
            'sentiment_timeline': lambda: self._chart_sentiment_timeline(articles, *need_mpl(), datetime, L),
            'sentiment_distribution': lambda: self._chart_sentiment_distribution(articles, need_mpl()[0], L),
            'theme_distribution': lambda: self._chart_theme_distribution(articles, need_mpl()[0], L),
            'commodities_evolution': lambda: self._chart_commodities_evolution(*need_mpl(), datetime, L, lang),
            'market_indices': lambda: self._chart_market_indices(*need_mpl(), datetime, L, lang),
            'fear_greed_gauge': lambda: report_blocks.fear_greed(snapshot, lang),
            'snapshot_indices': lambda: report_blocks.indices_table(snapshot, lang),
            'snapshot_commodities': lambda: report_blocks.commodities_table(snapshot, lang),
            'facteur_z_table': lambda: report_blocks.facteur_z(snapshot, lang),
            'quant_lab_summary': lambda: report_blocks.quant_lab(snapshot, lang),
            'energy_stress_gauge': lambda: report_blocks.energy_security(snapshot, lang),
        }
        out: 'OrderedDict[str, str]' = OrderedDict()
        for cid in chart_ids or []:
            if cid in out:
                continue
            if cid not in dispatch:
                self.logger.warning("Unknown chart id: %s", cid)
                continue
            try:
                block = dispatch[cid]()
            except ImportError:
                self.logger.error("matplotlib is not installed -- chart '%s' skipped", cid)
                continue
            except Exception:
                self.logger.exception("Error generating chart '%s'", cid)
                continue
            if block:
                out[cid] = block
        return out

    def generate_selected_charts(self, chart_ids: list, articles: list, date_from: str = None, date_to: str = None,
                                 snapshot: dict = None, lang: str = 'fr') -> str:
        """Compatibilité : tous les graphiques demandés dans un seul conteneur (page « Analyse IA » à la carte)."""
        blocks = self.generate_chart_blocks(chart_ids, articles, date_from, date_to, snapshot, lang)
        if not blocks:
            return ''
        return '<div class="gp-figrow">' + ''.join(blocks.values()) + '</div>'

    # ------------------------------------------------------------------
    # Aides sentiment
    # ------------------------------------------------------------------

    @staticmethod
    def _classify_sentiment(article: dict):
        """positive | neutral_positive | neutral_negative | negative, ou None si l'article n'a pas été analysé
        (audit B9 : un article `deferred` n'est pas « neutre », il est absent des graphiques de sentiment)."""
        if article.get('scored') is False:
            return None
        if (article.get('analysis_model') or '') in ('deferred', 'none') and article.get('scored') is None:
            try:
                from Flask.services.report_corpus import is_scored
            except ImportError:
                from services.report_corpus import is_scored
            if not is_scored(article):
                return None
        ds = (article.get('detailed_sentiment') or '').lower().strip()
        if 'positive' in ds and 'neutral' in ds:
            return 'neutral_positive'
        if 'negative' in ds and 'neutral' in ds:
            return 'neutral_negative'
        if 'positive' in ds:
            return 'positive'
        if 'negative' in ds or 'negatif' in ds or 'négatif' in ds:
            return 'negative'
        score = article.get('roberta_score')
        if score is not None:
            try:
                score = float(score)
            except (TypeError, ValueError):
                return 'neutral_positive'
            if score > 0.3:
                return 'positive'
            if score > 0.05:
                return 'neutral_positive'
            if score > -0.3:
                return 'neutral_negative'
            return 'negative'
        st = (article.get('sentiment_type') or article.get('sentiment') or '').lower()
        if 'positif' in st or 'positive' in st:
            return 'positive'
        if 'negatif' in st or 'negative' in st or 'négatif' in st:
            return 'negative'
        return 'neutral_positive'

    @staticmethod
    def _parse_pub_date(article: dict):
        raw = article.get('pub_date')
        if not raw:
            return None
        if isinstance(raw, datetime):
            return raw
        for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%SZ'):
            try:
                return datetime.strptime(str(raw)[:26], fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _extract_theme(article: dict, other: str = 'Autre') -> str:
        theme = article.get('theme')
        if theme:
            t = str(theme).strip()
            if '_' in t or t.startswith('http'):
                t = t.replace('_', ' ').replace('-', ' ').title()
            return t[:40]
        cat = article.get('category') or article.get('feed_category') or ''
        if cat and len(cat) < 40:
            return str(cat).strip()
        feed_name = article.get('feed_name') or ''
        if feed_name and len(feed_name) < 40:
            return str(feed_name).strip()
        return other

    # ------------------------------------------------------------------
    # Style matplotlib « papier »
    # ------------------------------------------------------------------

    @staticmethod
    def _style_ax(ax):
        ax.set_facecolor(MPL_PAPER)
        ax.tick_params(colors=MPL_INK, labelsize=7.5)
        ax.xaxis.label.set_color(MPL_INK)
        ax.yaxis.label.set_color(MPL_INK)
        ax.title.set_color(MPL_INK)
        for spine in ax.spines.values():
            spine.set_color(MPL_GRID)
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.grid(True, alpha=0.6, linestyle='--', color=MPL_GRID)

    @staticmethod
    def _legend(ax, **kw):
        return ax.legend(fontsize=7.5, framealpha=0.95, facecolor=MPL_PAPER, edgecolor=MPL_GRID, labelcolor=MPL_INK, **kw)

    @staticmethod
    def _fig_to_base64(fig, plt) -> str:
        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight', facecolor=fig.get_facecolor())
        plt.close(fig)
        buf.seek(0)
        return base64.b64encode(buf.read()).decode('utf-8')

    @staticmethod
    def _image_figure(fig_id: str, img_b64: str, title: str, legend: str) -> str:
        import html as _h
        body = f'<img src="data:image/png;base64,{img_b64}" alt="{_h.escape(title, quote=True)}">'
        return report_blocks.figure(fig_id, title, body, _h.escape(legend))

    def _sent_labels(self, L):
        return [L['sent_positive'], L['sent_neutral_positive'], L['sent_neutral_negative'], L['sent_negative']]

    # ------------------------------------------------------------------
    # Évolution du sentiment
    # ------------------------------------------------------------------

    def _chart_sentiment_timeline(self, articles, plt, mdates, dt_mod, L) -> str:
        if not articles:
            return ''
        points = []
        for art in articles:
            d = self._parse_pub_date(art)
            cat = self._classify_sentiment(art)
            if d and cat is not None:
                points.append((d, cat))
        if not points:
            return ''
        span = max(d for d, _ in points) - min(d for d, _ in points)
        # fenêtre de 48-72 h : classes de 6 h (trois points par jour ne dessinent rien) ; au-delà : classes d'un jour
        step_h = 6 if span <= timedelta(days=4) else 24
        bins = defaultdict(lambda: {c: 0 for c in SENT_CATS})
        for d, cat in points:
            key = d.replace(minute=0, second=0, microsecond=0) - timedelta(hours=d.hour % step_h)
            bins[key][cat] += 1
        keys = sorted(bins)
        if step_h == 24 and len(keys) > 3:                       # le jour en cours est incomplet : écarté s'il en reste assez
            today = dt_mod.now().replace(hour=0, minute=0, second=0, microsecond=0)
            keys = [k for k in keys if k < today] or keys
        if len(keys) < 3:
            return ''
        fig, ax = plt.subplots(figsize=(7, 3), dpi=120, facecolor=MPL_PAPER)
        ax.stackplot(keys, *[[bins[k][c] for k in keys] for c in SENT_CATS], labels=self._sent_labels(L),
                     colors=SENT_COLORS, alpha=0.85)
        if step_h == 6:
            ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 12]))
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m %Hh'))
        else:
            ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=10))
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m'))
        self._legend(ax, loc='upper left', ncol=4)
        ax.set_ylabel(L['chart_articles_per_day'] if step_h == 24 else L['chart_articles_per_6h'], fontsize=8)
        self._style_ax(ax)
        fig.autofmt_xdate(rotation=30)
        fig.tight_layout(pad=1.5)
        period = L['period_range'].format(a=keys[0].strftime('%Y-%m-%d'), b=keys[-1].strftime('%Y-%m-%d'))
        return self._image_figure('sentiment_timeline', self._fig_to_base64(fig, plt), L['fig_sentiment_timeline'],
                                  L['legend_sentiment_timeline'].format(period=period))

    # ------------------------------------------------------------------
    # Répartition des sentiments (anneau + tableau)
    # ------------------------------------------------------------------

    def _chart_sentiment_distribution(self, articles, plt, L) -> str:
        if not articles:
            return ''
        counts = Counter(c for c in (self._classify_sentiment(a) for a in articles) if c)
        sizes = [counts.get(c, 0) for c in SENT_CATS]
        if sum(sizes) == 0:
            return ''
        filtered = [(l, s, c) for l, s, c in zip(self._sent_labels(L), sizes, SENT_COLORS) if s > 0]
        f_labels, f_sizes, f_colors = zip(*filtered)
        total = sum(f_sizes)
        fig, (ax_pie, ax_tbl) = plt.subplots(1, 2, figsize=(6.4, 2.9), dpi=110, facecolor=MPL_PAPER,
                                             gridspec_kw={'width_ratios': [1, 1]})
        wedges, texts, autotexts = ax_pie.pie(f_sizes, labels=f_labels, colors=f_colors, autopct='%1.0f%%', startangle=90,
                                              pctdistance=0.78, wedgeprops=dict(width=0.42, edgecolor=MPL_PAPER, linewidth=1.5))
        for t in texts:
            t.set_fontsize(7.5)
            t.set_color(MPL_INK)
        for t in autotexts:
            t.set_fontsize(7)
            t.set_color('white')
            t.set_fontweight('bold')
        ax_pie.text(0, 0, str(total), ha='center', va='center', fontsize=15, fontweight='bold', color=MPL_INK)
        ax_pie.set_title(L['chart_split'], fontsize=8, color=MPL_MUTED, pad=6)
        ax_tbl.axis('off')
        rows = [[lbl, f'{cnt}', f'{cnt / total * 100:.0f}%'] for lbl, cnt in zip(f_labels, f_sizes)]
        rows.append([L['chart_total'], str(total), '100%'])
        tbl = ax_tbl.table(cellText=rows, colLabels=[L['chart_sentiment_col'], L['chart_count_col'], L['chart_pct_col']],
                           loc='center', cellLoc='center')
        tbl.auto_set_font_size(False)
        tbl.set_fontsize(8)
        tbl.scale(1, 1.4)
        for (row, col), cell in tbl.get_celld().items():
            cell.set_edgecolor(MPL_GRID)
            if row == 0:
                cell.set_facecolor('#f3f6fb')
                cell.set_text_props(fontweight='bold', color=MPL_INK)
            elif row == len(rows):
                cell.set_facecolor('#f3f6fb')
                cell.set_text_props(fontweight='bold', color=MPL_INK)
            else:
                cell.set_facecolor(MPL_PAPER)
                cell.set_text_props(color=MPL_INK)
        ax_tbl.set_title(L['chart_detail'], fontsize=8, color=MPL_MUTED, pad=6)
        fig.tight_layout(pad=1.5)
        return self._image_figure('sentiment_distribution', self._fig_to_base64(fig, plt), L['fig_sentiment_distribution'],
                                  L['legend_sentiment_distribution'].format(n=total))

    # ------------------------------------------------------------------
    # Répartition par thème (barres empilées)
    # ------------------------------------------------------------------

    def _chart_theme_distribution(self, articles, plt, L) -> str:
        if not articles:
            return ''
        theme_counts = defaultdict(lambda: {c: 0 for c in SENT_CATS})
        n_scored = 0
        for art in articles:
            cat = self._classify_sentiment(art)
            if cat is None:
                continue
            theme_counts[self._extract_theme(art, L['chart_other'])][cat] += 1
            n_scored += 1
        if not theme_counts:
            return ''
        ranked = sorted(theme_counts.items(), key=lambda x: sum(x[1].values()), reverse=True)[:10]
        ranked.reverse()
        themes = [t for t, _ in ranked]
        fig, ax = plt.subplots(figsize=(7, 3.5), dpi=120, facecolor=MPL_PAPER)
        y_pos = range(len(themes))
        left = [0] * len(themes)
        for cat, label, color in zip(SENT_CATS, self._sent_labels(L), SENT_COLORS):
            widths = [theme_counts[t][cat] for t in themes]
            ax.barh(y_pos, widths, left=left, label=label, color=color, height=0.55, edgecolor='white', linewidth=0.5)
            left = [l + w for l, w in zip(left, widths)]
        ax.set_yticks(list(y_pos))
        ax.set_yticklabels([t[:28] + '…' if len(t) > 28 else t for t in themes], fontsize=7.5, color=MPL_INK)
        ax.set_xlabel(L['chart_articles'], fontsize=8)
        self._style_ax(ax)
        self._legend(ax, loc='lower right', ncol=2)
        fig.tight_layout(pad=1.5)
        return self._image_figure('theme_distribution', self._fig_to_base64(fig, plt), L['fig_theme_distribution'],
                                  L['legend_theme_distribution'].format(n=n_scored))

    # ------------------------------------------------------------------
    # Historique de cours (3 mois)
    # ------------------------------------------------------------------

    def _fetch_history(self, symbol: str, period: str = '3mo'):
        """[{date, close}] ou None (orchestrateur Flask, connecteur Yahoo, yfinance direct)."""
        try:
            from flask import current_app
            orchestrator = current_app.config.get('market_orchestrator')
            if orchestrator:
                data = orchestrator.get_historical_data(symbol, period=period, module='chart')
                if data and data.get('success') and data.get('data'):
                    return [{'date': d['date'], 'close': d['close']} for d in data['data']]
        except Exception:
            pass
        try:
            from Flask.modules.economic.connectors.yfinance import YFinanceConnector
            data = YFinanceConnector().get_historical_data(symbol, period=period)
            if data and data.get('success') and data.get('data'):
                return [{'date': d['date'], 'close': d['close']} for d in data['data']]
        except Exception:
            pass
        try:
            import yfinance as yf_mod
            hist = yf_mod.Ticker(symbol).history(period=period)
            if hist is not None and len(hist) > 0:
                return [{'date': idx.strftime('%Y-%m-%d') if hasattr(idx, 'strftime') else str(idx)[:10],
                         'close': float(row['Close'])} for idx, row in hist.iterrows()]
        except Exception:
            pass
        return None

    def _rebased_series(self, symbols: dict, dt_mod):
        series = {}
        for symbol, (name, color) in symbols.items():
            history = self._fetch_history(symbol, '3mo')
            if not history or len(history) < 2:
                continue
            dates, values, base = [], [], None
            for point in history:
                try:
                    d = dt_mod.strptime(str(point.get('date', ''))[:10], '%Y-%m-%d')
                    p = float(point.get('close', 0))
                except (ValueError, TypeError):
                    continue
                if base is None:
                    base = p
                if base:
                    dates.append(d)
                    values.append((p - base) / base * 100)
            if dates:
                series[symbol] = (name, dates, values, color)
        return series

    def _line_figure(self, fig_id, series, plt, mdates, L, title, legend):
        fig, ax = plt.subplots(figsize=(6.4, 3), dpi=110, facecolor=MPL_PAPER)
        for name, dates, values, color in series.values():
            ax.plot(dates, values, label=name, color=color, linewidth=1.6)
        ax.axhline(y=0, color='#8895a7', linewidth=0.8, linestyle='--')
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m'))
        ax.xaxis.set_major_locator(mdates.AutoDateLocator())
        self._style_ax(ax)
        self._legend(ax, loc='best')
        ax.set_ylabel(L['chart_variation'], fontsize=8)
        fig.autofmt_xdate(rotation=30)
        fig.tight_layout()
        return self._image_figure(fig_id, self._fig_to_base64(fig, plt), title, legend)

    def _chart_commodities_evolution(self, plt, mdates, dt_mod, L, lang) -> str:
        names = {'GC=F': ('Or' if lang == 'fr' else 'Gold', '#b8860b'), 'BZ=F': ('Brent', '#14213d'),
                 'NG=F': ('Gaz naturel' if lang == 'fr' else 'Natural gas', '#4a8fd9'), 'HG=F': ('Cuivre' if lang == 'fr' else 'Copper', '#d9731a')}
        series = self._rebased_series(names, dt_mod)
        if not series:
            return ''
        return self._line_figure('commodities_evolution', series, plt, mdates, L, L['fig_commodities_evolution'],
                                 L['legend_commodities_evolution'])

    def _chart_market_indices(self, plt, mdates, dt_mod, L, lang) -> str:
        series = self._rebased_series({'^GSPC': ('S&P 500', '#0a57b0'), '^FCHI': ('CAC 40', '#d64533'),
                                       '^N225': ('Nikkei 225', '#2e9e5b'), '^GDAXI': ('DAX', '#d9a400')}, dt_mod)
        if not series:
            return ''
        return self._line_figure('market_indices', series, plt, mdates, L, L['fig_market_indices'], L['legend_market_indices'])


# ------------------------------------------------------------------
# Lieux stratégiques (observation satellite)
# ------------------------------------------------------------------

# (clé, latitude, longitude, libellé fr, libellé en, alias) — un lieu = UNE entrée : « ormuz » et « hormuz » ne produisent
# plus deux blocs (audit A4). Détection par mots entiers sur texte sans accent.
_PLACES = [
    ('gibraltar', 36.14, -5.35, 'Détroit de Gibraltar', 'Strait of Gibraltar', ['gibraltar']),
    ('hormuz', 26.57, 56.25, "Détroit d'Ormuz", 'Strait of Hormuz', ['ormuz', 'hormuz']),
    ('suez', 30.46, 32.34, 'Canal de Suez', 'Suez Canal', ['suez']),
    ('bab_el_mandeb', 12.58, 43.33, 'Bab el-Mandeb', 'Bab el-Mandeb', ['bab el-mandeb', 'bab el mandeb', 'bab al-mandab']),
    ('malacca', 2.50, 101.80, 'Détroit de Malacca', 'Strait of Malacca', ['malacca']),
    ('taiwan', 23.70, 120.96, 'Détroit de Taïwan', 'Taiwan Strait', ['taiwan']),
    ('red_sea', 20.0, 38.5, 'Mer Rouge', 'Red Sea', ['mer rouge', 'red sea']),
    ('ukraine', 48.38, 31.17, 'Ukraine', 'Ukraine', ['ukraine']),
    ('kyiv', 50.45, 30.52, 'Kiev', 'Kyiv', ['kiev', 'kyiv']),
    ('odesa', 46.48, 30.73, 'Odessa', 'Odesa', ['odessa', 'odesa']),
    ('sevastopol', 44.62, 33.53, 'Sébastopol', 'Sevastopol', ['sebastopol', 'sevastopol']),
    ('kashmir', 34.08, 74.80, 'Cachemire', 'Kashmir', ['cachemire', 'kashmir']),
    ('north_kivu', -1.68, 29.04, 'Nord-Kivu', 'North Kivu', ['nord-kivu', 'north kivu']),
    ('goma', -1.68, 29.23, 'Goma', 'Goma', ['goma']),
    ('djibouti', 11.59, 43.15, 'Djibouti', 'Djibouti', ['djibouti']),
    ('sanaa', 15.35, 44.21, 'Sanaa', 'Sanaa', ['sanaa']),
    ('aden', 12.79, 45.02, 'Aden', 'Aden', ['aden']),
    ('natanz', 33.72, 51.73, 'Natanz (Iran)', 'Natanz (Iran)', ['natanz']),
    ('isfahan', 32.65, 51.68, 'Ispahan (Iran)', 'Isfahan (Iran)', ['ispahan', 'isfahan']),
    ('bushehr', 28.97, 50.84, 'Bushehr (Iran)', 'Bushehr (Iran)', ['bushehr']),
    ('tartus', 34.89, 35.89, 'Tartous (Syrie)', 'Tartus (Syria)', ['tartous', 'tartus']),
    ('khartoum', 15.59, 32.53, 'Khartoum', 'Khartoum', ['khartoum']),
    ('port_sudan', 19.62, 37.22, 'Port-Soudan', 'Port Sudan', ['port-soudan', 'port sudan']),
    ('shanghai', 31.23, 121.47, 'Shanghai', 'Shanghai', ['shanghai']),
    ('shenzhen', 22.54, 114.06, 'Shenzhen', 'Shenzhen', ['shenzhen']),
    ('northern_sea_route', 72.0, 68.0, 'Route du Nord (Sevmorput)', 'Northern Sea Route (Sevmorput)',
     ['sevmorput', 'route maritime du nord', 'northern sea route']),
    ('panama', 9.08, -79.68, 'Canal de Panama', 'Panama Canal', ['panama']),
    ('bosphorus', 41.12, 29.07, 'Détroit du Bosphore', 'Bosphorus Strait', ['bosphore', 'bosphorus']),
]
PLACES = {key: {'lat': lat, 'lon': lon, 'fr': fr, 'en': en, 'aliases': aliases} for key, lat, lon, fr, en, aliases in _PLACES}

# Ancienne forme (alias → (lat, lon, libellé)), conservée pour les appels existants
STRATEGIC_LOCATIONS = {alias: (p['lat'], p['lon'], p['fr']) for p in PLACES.values() for alias in p['aliases']}


def _fold(text: str) -> str:
    text = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


_PLACE_RX = {key: re.compile(r'(?<![a-z0-9])(?:' + '|'.join(re.escape(a) for a in p['aliases']) + r')(?![a-z0-9])')
             for key, p in PLACES.items()}


def detect_strategic_locations(text: str, max_n: int = 3):
    """[(clé, nombre de mentions)] des lieux cités dans `text`, du plus mentionné au moins mentionné. Mots entiers (« aden »
    ne se déclenche pas dans « Madeleine »), un lieu une seule fois quelle que soit son orthographe."""
    folded = _fold(text)
    found = [(key, len(rx.findall(folded))) for key, rx in _PLACE_RX.items()]
    found = [f for f in found if f[1] > 0]
    found.sort(key=lambda x: (-x[1], x[0]))
    return found[:max_n]


def _geocode_location(name: str):
    """(lat, lon, libellé fr, clé) pour un nom de lieu : table des lieux stratégiques d'abord, Nominatim sinon."""
    if name in PLACES:                                   # clé de la table (« red_sea ») : jamais un nom à chercher ailleurs
        p = PLACES[name]
        return (p['lat'], p['lon'], p['fr'], name)
    folded = _fold(name).strip()
    for key, rx in _PLACE_RX.items():
        if rx.search(folded):
            p = PLACES[key]
            return (p['lat'], p['lon'], p['fr'], key)
    try:
        import requests
        resp = requests.get('https://nominatim.openstreetmap.org/search', params={'q': name, 'format': 'json', 'limit': 1},
                            headers={'User-Agent': 'GEOPOL-Analytics/1.0'}, timeout=5)
        if resp.ok and resp.json():
            r = resp.json()[0]
            return (float(r['lat']), float(r['lon']), r.get('display_name', name)[:50], None)
    except Exception as e:
        logger.debug("[SAT-SNAP] Geocoding failed for '%s': %s", name, e)
    return None


GIBS_WMS_BASE = 'https://gibs.earthdata.nasa.gov/wms/epsg4326/best/'


def gibs_snapshot(lat: float, lon: float, delta: float = 1.5,
                  layer: str = 'VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11',
                  date: str = None, width: int = 512, height: int = 512,
                  img_format: str = 'image/jpeg') -> dict:
    """Image GIBS (WMS) d'une emprise pour un jour.

    Returns:
        {'image': data URI ou None, 'date': jour demandé (AAAA-MM-JJ), 'reason': None ou la raison de l'absence,
        'status': code HTTP quand la raison est 'http'}. Raisons : 'blank' (GIBS sert une image vide : aucune image du
        produit sur l'emprise ce jour-là), 'service_error' (exception WMS), 'http', 'too_small' (réponse trop courte
        pour être une image), 'unreadable', 'unreachable' (réseau, délai).

    Le WMS ne dit pas la date de l'image qu'il sert (aucun en-tête `layer-time-actual`, à la différence des tuiles
    WMTS), mais pour un produit quotidien il ne se replie pas sur un autre jour : un jour sans image sur l'emprise
    donne une image vide. Relevé du 09/12/2026, détroit d'Ormuz, bande jour/nuit de NOAA-20 : image le 06/12 et le
    07/12, image vide le 08/12 (le détroit tombe entre deux fauchées), image vide sans TIME. Une image servie est donc
    celle du jour demandé, journée UTC de GIBS (audit satellite, 4.2).
    """
    import requests
    if date is None:
        date = (datetime.utcnow() - timedelta(days=1)).strftime('%Y-%m-%d')
    out = {'image': None, 'date': date, 'reason': None, 'status': None}

    bbox = f"{lon - delta},{lat - delta},{lon + delta},{lat + delta}"
    params = {
        'SERVICE': 'WMS', 'REQUEST': 'GetMap', 'VERSION': '1.1.1',
        'LAYERS': layer, 'FORMAT': img_format,
        'WIDTH': width, 'HEIGHT': height,
        'SRS': 'EPSG:4326', 'BBOX': bbox, 'TIME': date,
    }
    try:
        resp = requests.get(GIBS_WMS_BASE, params=params, timeout=15)
    except Exception as e:
        logger.warning("[SAT-SNAP] GIBS injoignable pour layer=%s : %s", layer, e.__class__.__name__)
        return {**out, 'reason': 'unreachable'}
    content = resp.content or b''
    if 'xml' in resp.headers.get('Content-Type', '') or b'ServiceException' in content[:500]:
        logger.debug("[SAT-SNAP] GIBS returned error XML for layer=%s", layer)
        return {**out, 'reason': 'service_error'}
    if not resp.ok:
        return {**out, 'reason': 'http', 'status': resp.status_code}
    if len(content) <= 2000:
        return {**out, 'reason': 'too_small'}
    state = _gibs_image_state(content)
    if state != 'image':
        logger.info("[SAT-SNAP] GIBS image %s pour layer=%s date=%s", state, layer, date)
        return {**out, 'reason': state}
    ext = 'jpeg' if 'jpeg' in img_format else 'png'
    return {**out, 'image': f"data:image/{ext};base64,{base64.b64encode(content).decode()}"}


def fetch_gibs_snapshot(lat: float, lon: float, delta: float = 1.5,
                        layer: str = 'VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11',
                        date: str = None, width: int = 512, height: int = 512,
                        img_format: str = 'image/jpeg') -> str | None:
    """Image GIBS en data URI, ou None ; la raison d'une absence est dans `gibs_snapshot`."""
    return gibs_snapshot(lat, lon, delta=delta, layer=layer, date=date, width=width, height=height,
                         img_format=img_format)['image']


def _gibs_image_state(content: bytes) -> str:
    """'image', 'blank' ou 'unreadable'. Pour un jour sans image, GIBS ne répond pas d'erreur : il sert un PNG
    entièrement transparent ou un JPEG entièrement noir (relevés du 08/12/2026 : Suomi NPP, 2 367 octets ; MODIS Terra
    7-2-1, 3 740 octets ; audit satellite, B5). Une nuit réellement noire reste opaque en PNG : elle n'est pas vide."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(content)) as img:
            if img.mode in ('RGBA', 'LA', 'PA') or (img.mode == 'P' and 'transparency' in img.info):
                alpha = img.convert('RGBA').getchannel('A')
                if alpha.getextrema()[1] == 0:
                    return 'blank'
            if img.format == 'JPEG':
                extrema = img.convert('RGB').getextrema()
                if max(high for _, high in extrema) <= 2:
                    return 'blank'
            return 'image'
    except Exception as e:
        logger.debug("[SAT-SNAP] image GIBS illisible : %s", e)
        return 'unreadable'


def _gibs_image_is_blank(content: bytes) -> bool:
    """Image vide ou illisible : rien à publier."""
    return _gibs_image_state(content) != 'image'


# Produits des figures satellite (audit satellite, B5 et 4.2) : (clé du libellé, produit GIBS, format, facteur
# d'emprise, nom de la source). Tous quotidiens, vivants (essayés le 08/12/2026). Le troisième, infrarouge, est omis
# avec `include_ir=False`.
SAT_FIGURE_PRODUCTS = (
    ('sat_dnb', 'VIIRS_NOAA20_DayNightBand_At_Sensor_Radiance', 'image/png', 1.2, 'VIIRS NOAA-20 Day/Night'),
    ('sat_fc', 'VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11', 'image/jpeg', 0.5, 'VIIRS NOAA-20 M3-I3-M11'),
    ('sat_m11', 'VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1', 'image/jpeg', 0.7, 'VIIRS NOAA-21 M11-I2-I1'),
)


def _coords(lat: float, lon: float, L: dict) -> str:
    """« 36.14°N, 5.35°O » : hémisphères écrits, jamais une longitude négative suivie de E."""
    ns = L['hemi_n'] if lat >= 0 else L['hemi_s']
    ew = L['hemi_e'] if lon >= 0 else L['hemi_w']
    return f"{abs(lat):.2f}°{ns}, {abs(lon):.2f}°{ew}"


def _why(shot: dict, L: dict) -> str:
    return L['sat_why_' + shot['reason']].format(status=shot.get('status'))


def generate_satellite_block(location_name: str, date: str = None, include_ir: bool = True, lang: str = 'fr') -> str:
    """Figure « observation satellite » d'un lieu : VIIRS jour/nuit (NOAA-20), VIIRS fausses couleurs M3-I3-M11
    (NOAA-20) et, avec `include_ir`, M11-I2-I1 (NOAA-21), d'un même jour (par défaut la veille UTC).

    Chaque image porte sa date (journée UTC de GIBS). Un produit sans image est nommé dans la note avec sa raison, au
    lieu d'être écarté en silence ; sans aucune image, la figure le dit, sans numéro de figure (audit satellite, 4.2).
    Retourne '' seulement si le lieu ne se géocode pas."""
    import html as _h
    L = labels(lang)
    geo = _geocode_location(location_name)
    if not geo:
        return ''
    lat, lon, label_fr, key = geo
    label = PLACES[key][lang if lang in ('fr', 'en') else 'fr'] if key else label_fr
    is_strait = any(w in label.lower() for w in ('détroit', 'strait', 'canal', 'canal', 'bab', 'port'))
    base_delta = 0.8 if is_strait else 1.5
    day = date or (datetime.utcnow() - timedelta(days=1)).strftime('%Y-%m-%d')

    shots, sources, missing = [], [], []
    for label_key, layer, fmt, factor, source_name in SAT_FIGURE_PRODUCTS:
        if label_key == 'sat_m11' and not include_ir:
            continue
        caption = L[label_key]
        shot = gibs_snapshot(lat, lon, delta=base_delta * factor, date=day, layer=layer, img_format=fmt,
                             width=768, height=768)
        if shot['image']:
            dated = f"{caption} — {shot['date']}"
            shots.append(f'<figure><img src="{shot["image"]}" alt="{_h.escape(dated, quote=True)} — '
                         f'{_h.escape(label, quote=True)}"><figcaption>{_h.escape(dated)}</figcaption></figure>')
            sources.append(source_name)
        else:
            missing.append(f"{_h.escape(caption)} ({_h.escape(_why(shot, L))})")

    coords = f"{L['coordinates']}{L['colon']}{_coords(lat, lon, L)}"
    fig_id = f'satellite:{key or _fold(location_name)}'
    title = L['fig_satellite'].format(place=label)
    if not shots:
        note = f"{L['sat_none'].format(day=day)}{L['colon']}{' ; '.join(missing)} — {coords}"
        return report_blocks.figure(fig_id, title, '', note, numbered=False)
    parts = [f"{L['sat_source']}{L['colon']}{_h.escape(' / '.join(sources))}", L['sat_day'].format(day=day), coords]
    if missing:
        parts.append(f"{L['sat_missing']}{L['colon']}{' ; '.join(missing)}")
    body = '<div class="gp-sat">' + ''.join(shots) + '</div>'
    return report_blocks.figure(fig_id, title, body, ' — '.join(parts))


# ------------------------------------------------------------------
# Factory
# ------------------------------------------------------------------

def create_chart_generator() -> ChartGenerator:
    """Create and return a ChartGenerator instance."""
    return ChartGenerator()
