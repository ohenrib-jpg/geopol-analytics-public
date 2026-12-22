<p align="center">
  <img src="docs/assets/img/logo.png" alt="GEOPOL Analytics" width="120">
</p>

<h1 align="center">GEOPOL Analytics</h1>

<p align="center">
  <strong>Causal Intelligence Engine for Geopolitical & Market Analysis</strong>
</p>

<p align="center">
  <a href="https://ohenrib-jpg.github.io/geopol-analytics-public/">Vitrine &amp; méthodologie</a>
  &nbsp;&middot;&nbsp;
  <a href="https://ohenrib-jpg.github.io/geopol-analytics-public/methodology.html">Methodology</a>
</p>


> **Statut — 22 décembre 2026.** Le service en ligne *geopolanalytics.fr* a fermé après un an de développement solo. Ce dépôt en conserve le code, la
> méthodologie publique et les audits de données. Il ne contient aucune donnée collectée ni aucun secret : pour le faire
> tourner, il faut ses propres bases, clés d'API et flux. Vitrine et méthodologie : <https://ohenrib-jpg.github.io/geopol-analytics-public/>.
Il s'agit de la version aboutie du projet GeopolAnalytics débuté en Décembre 2025. 
>
> **Status — 22 December 2026.** The online service has closed. This repository preserves its code, public methodology
> and data audits, without collected data or credentials.

---

> **FR** &mdash; Moteur d'intelligence causale qui croise en temps reel plus de 900 flux RSS, 8 reseaux sociaux, 45+ connecteurs institutionnels et des capteurs physiques (AIS, foudre, SDR ionospherique) pour detecter les mecanismes causaux intemporels qui relient evenements geopolitiques, mouvements de marche et tensions strategiques. Fonde sur la cliodynamique (Turchin) et les mecanismes de transmission de crise (Boyer), le systeme apprend de ses propres predictions via une boucle de retroaction fermee.

> **EN** &mdash; A causal intelligence engine that cross-correlates 900+ RSS feeds, 8 social platforms, 45+ institutional APIs, and physical sensors (AIS, lightning, ionospheric SDR) to detect the timeless causal mechanisms linking geopolitical events, market movements, and strategic tensions. Built on cliodynamics (Turchin) and Boyer crisis transmission mechanisms, the system learns from its own predictions through a closed feedback loop.

> **ES** &mdash; Motor de inteligencia causal que cruza en tiempo real mas de 900 fuentes RSS, 8 redes sociales, mas de 45 conectores institucionales y sensores fisicos (AIS, rayos, SDR ionosferico) para detectar los mecanismos causales atemporales que conectan eventos geopoliticos, movimientos de mercado y tensiones estrategicas. Basado en la cliodinamica (Turchin) y los mecanismos de transmision de crisis (Boyer), el sistema aprende de sus propias predicciones a traves de un ciclo de retroalimentacion cerrado.

> **ZH** &mdash; 因果智能引擎，实时交叉分析900余个RSS信息源、8个社交平台、45余个机构数据接口及物理传感器（AIS船舶追踪、闪电监测、电离层SDR），以检测连接地缘政治事件、市场波动与战略紧张态势的永恒因果机制。系统基于历史动力学（图尔钦）与博耶危机传导机制构建，通过闭环反馈不断从自身预测中学习进化。

> **RU** &mdash; Каузальный аналитический движок, объединяющий в реальном времени свыше 900 RSS-источников, 8 социальных платформ, более 45 институциональных API и физические сенсоры (AIS, молниевая активность, ионосферный SDR) для выявления вневременных причинно-следственных механизмов, связывающих геополитические события, рыночные движения и стратегическую напряжённость. Построен на основе клиодинамики (Турчин) и механизмов передачи кризисов (Бойе), система обучается на собственных прогнозах через замкнутый контур обратной связи.

---

<p align="center">
  <img src="SNAPSHOOTS/Dashboard.png" alt="Main Dashboard — OMEGA Engine, Oracle, RSS analysis, sentiment tracking" width="100%">
</p>
<p align="center"><em>Main Dashboard &mdash; Real-time OMEGA Engine status, Oracle tension, sentiment evolution, DS_Agent briefs</em></p>

---

## Overview

GEOPOL Analytics is not a dashboard that shows data. It is an **analytical engine** that *thinks* about what it sees, *remembers* what happened before, and *acknowledges* what it doesn't know.

The system draws on **cliodynamics** (Peter Turchin, *Historical Dynamics*, *Secular Cycles*) and operates at the edge of quantitative history: events never repeat, but **causal mechanisms are timeless**. The same strategic logic that drove the Delian League drives NATO. The same speculative mechanics that inflated Dutch tulips inflated subprime mortgages. The same dependency trap that forced Sully to cultivate mulberry trees in 17th-century France constrains Japan's T-bond strategy today.

> *"History doesn't stutter, but it sure has a tendency to rhyme."* &mdash; attributed to Mark Twain

---

## The Intelligence Pipeline

```
COLLECT      900+ RSS, 8 social platforms, 45+ APIs, real-time streams
    |
ANALYZE      XLM-RoBERTa sentiment, SpaCy NER, Bayesian corroboration
    |
CORRELATE    OMEGA 32 metrics, Factor Z dissonance, Pattern Engine
    |
SYNTHESIZE   RAG (9 domains, FAISS + BGE-M3), multi-provider LLM
    |
MONITOR      Oracle scenarios, DS_Agent briefs, Game Theory, alerts
    |
TRADE-BOT    3-layer inertia, event-driven signals, ghost mode
    |
FEEDBACK     Trade-Bot -> Archiviste, OMEGA -> learned rules, Oracle -> precision
    '-------> back to CORRELATE (closed loop)
```

---

## Core Modules

### 00 &mdash; Theoretical Foundations

The system classifies causal chains using a taxonomy inspired by **Boyer's crisis transmission mechanisms**:

| Mechanism | Description | Historical Example |
|-----------|-------------|--------------------|
| **A &mdash; Speculative Bubble** | Price-value disconnection, herd behavior, leverage | Tulip Mania (1637), Subprime (2008) |
| **B &mdash; Trade Contagion** | Supply chain disruption, trade dependency | Smoot-Hawley (1930s), COVID supply crisis |
| **C &mdash; Monetary Transmission** | Interest rate divergence, capital flight | Asian Crisis (1997), negative real rates |
| **D &mdash; Liquidity Drain** | Central bank tightening, credit freeze | Repo Crisis (2019), FED QT |
| **E &mdash; Strategic Dependency** | Resource dependency, encirclement | Sully's mulberry trees, OPEC embargo (1973) |

### 01 &mdash; Multi-Source Collection

<p align="center">
  <img src="SNAPSHOOTS/Carte.png" alt="Geopolitical Map — conflict zones, RSS tensions, real-time layers" width="100%">
</p>
<p align="center"><em>Geopolitical Map &mdash; Armed conflicts (GDELT+ACLED), RSS tension heatmap, multi-layer overlays</em></p>

| Channel | Scale | Details |
|---------|-------|---------|
| **RSS Feeds** | 900+ feeds | 5 languages (FR/EN/RU/ZH/IT), quality-tiered |
| **Social Media** | 8 platforms | YouTube, Mastodon, Telegram, Bluesky, VKontakte, Weibo + more |
| **Institutional APIs** | 45+ connectors | FRED, IMF, BIS, World Bank, Eurostat, ACLED, GDELT, FIRMS, SEC 13F... |
| **Real-Time Streams** | 4 sensors | AIS maritime tracking, lightning (Blitzortung), OpenSky, ionospheric SDR |
| **Scheduled Tasks** | 180+ | 5 specialized Celery worker queues |

### 02 &mdash; NLP Analysis

- **Sentiment**: XLM-RoBERTa multilingual (5 languages), continuous learning via PyTorch
- **NER**: SpaCy with lazy-loaded models, geopolitical entity extraction
- **Corroboration**: Bayesian evidence fusion across sources (no single source trusted in isolation)
- **Thematic Classification**: Multi-theme scoring with domain-specific enrichment (conflict, material risk)

### 03 &mdash; Cross-Domain Correlation

<p align="center">
  <img src="SNAPSHOOTS/OMEGA.png" alt="OMEGA Engine — 3D causal graph with cross-domain connections" width="100%">
</p>
<p align="center"><em>OMEGA Engine &mdash; 3D causal graph (Three.js), cross-domain connections, Fear & Greed correlation node selected</em></p>

- **OMEGA Engine**: The system's heartbeat. Every 15 minutes, sweeps 32 live metrics (13 financial instruments + 19 OSINT counters) and detects significant deltas with 4-tier severity (CRITICAL / HIGH / MODERATE / STABLE). Cross-domain resonance amplifies signals when multiple domains vibrate simultaneously.

- **Factor Z**: An experimental *Information Dissonance Index* &mdash; quantifies the gap between mainstream media sentiment (RSS) and popular opinion (social networks). 8 statistical robustness corrections. No academic precedent.

- **Causal Pattern Engine**: Detects recurring multi-domain patterns over 20-day windows. Patterns that recur with consistent outcomes are promoted to *learned rules*, enriching the causal graph.

### 04 &mdash; AI Synthesis

<p align="center">
  <img src="SNAPSHOOTS/Rap1.png" alt="AI Report — page 1" width="45%">
  &nbsp;&nbsp;
  <img src="SNAPSHOOTS/Rap2.png" alt="AI Report — page 2" width="45%">
</p>
<p align="center"><em>AI-Generated Intelligence Report &mdash; Bilingual (FR/EN), with analytical charts, scenarios, satellite imagery, and source citations</em></p>

- **RAG Pipeline**: 3-stage Retrieve-Rank-Augment across 9 indexed knowledge domains. BGE-M3 embeddings (1024D) + FAISS vector search. Hybrid scoring: TF-IDF (40%) + semantic similarity (60%).
- **LLM Reports**: Multi-provider architecture (6 backends, automatic failover), bilingual FR/EN, auto-continuation on truncation.
- **Dempster-Shafer**: Evidence fusion under uncertainty. Each analytical domain contributes a mass function; inter-source conflict (K) is measured and exposed, never hidden.

### 05 &mdash; Continuous Monitoring

<p align="center">
  <img src="SNAPSHOOTS/ORACLE.png" alt="Oracle Prospectif — 6-panel dashboard" width="100%">
</p>
<p align="center"><em>Oracle Prospectif &mdash; Tension trajectory, epistemic envelope, strategic scenarios (Kashmir, Hormuz, Red Sea, Taiwan), Dempster-Shafer provenance</em></p>

- **Oracle Prospectif**: Forward-looking probabilistic scenarios at 1/4/12-week horizons. 4 domains (economic, political, emotional, game theory). 6-panel dashboard with epistemic envelope and signal provenance.
- **DS_Agent**: Autonomous intelligence daemon running continuous watch for emergent patterns.
- **Investo-Meter**: Geopolitical risk scoring per financial asset. Dynamic exposure via supply chain graph (Wikidata), institutional holders, 13F SEC filings (3.8M positions). Blended score: heatmap + country risk + sanctions.
- **Maslow Sovereignty Pyramid**: 5-level hierarchy of national sovereignty needs (Survival, Security, Economy, Autonomy, Influence), computed from live data per country.
- **Game Theory**: Nash equilibrium modeling of strategic actor decisions.

<p align="center">
  <img src="SNAPSHOOTS/GameTheory.png" alt="Game Theory — Nash equilibrium, coalition balance, Dempster-Shafer" width="100%">
</p>
<p align="center"><em>Game Theory &mdash; Nash equilibrium (Hamas-Israel), strategic delta, Dempster-Shafer fusion, geopolitical alliances, coalition balance</em></p>

### 05.5 &mdash; Quant-Lab & Strategic Flows

<p align="center">
  <img src="SNAPSHOOTS/Quant-Lab.png" alt="Quant-Lab — Oil refining crack spread analysis" width="100%">
</p>
<p align="center"><em>Quant-Lab &mdash; Oil refining crack spread 3-2-1 (WTI/Brent), real-time margin analysis</em></p>

<p align="center">
  <img src="SNAPSHOOTS/Materiaux.png" alt="Strategic Flows — Sankey diagram of critical materials" width="100%">
</p>
<p align="center"><em>Strategic Flows &mdash; Sankey diagram mapping critical materials to applications and industrial sectors</em></p>

### 05.6 &mdash; Investo-Meter

<p align="center">
  <img src="SNAPSHOOTS/ExempleTicker.png" alt="Investo-Meter — Ticker analysis with causal graph and supply chain" width="100%">
</p>
<p align="center"><em>Investo-Meter &mdash; INTC ticker: price chart, geopolitical exposure (8 countries), 3D causal intelligence graph, supply chain tree</em></p>

### 05.7 &mdash; Trade-Bot

The operational terminus of the intelligence pipeline. Consumes every upstream system's output and synthesizes **event-driven trading decisions** through a 3-layer inertia model:

| Layer | Horizon | Signal Sources | Weight |
|-------|---------|----------------|--------|
| **Tactical** | 1-5 days | OMEGA deltas, Factor Z spikes, AIS anomalies | 30% |
| **Strategic** | 1-4 weeks | Oracle tension, Quant-Lab TA, causal chain triggers | 40% |
| **Structural** | 1-6 months | Archiviste Boyer mechanisms, Maslow pyramid, real rates | 30% |

**Design principles**: Ghost mode (silence is a valid output), full audit trail in PostgreSQL, refutation before action (counter-argument required), no positional memory in the LLM analyst.

### 05.7b &mdash; Feedback Loop

Three feedback channels close the intelligence cycle:

1. **Trade-Bot &rarr; Archiviste**: Decision outcomes update causal chain reliability (Bayesian half-life)
2. **OMEGA &rarr; Learned Rules**: Recurring patterns with consistent outcomes are promoted
3. **Oracle &rarr; Trade-Bot Confidence**: Scenario hit rate feeds into future decision weighting

The system becomes more precise over time &mdash; not through retraining a model, but through accumulating verified causal evidence.

### Archiviste V5 &mdash; The System's Library

The **memory and reference library** of the intelligence engine. Ingests academic papers, central bank reports, and historical analyses into indexed sections with extracted keywords, crisis types, asset classes, and Boyer mechanisms.

Four automated connectors continuously enrich the library:
- **NBER** &mdash; daily working papers
- **IMF** &mdash; weekly Excel reports
- **Herodote** &mdash; Wednesday historical articles
- **Persee** &mdash; Friday academic archives

---

## Tech Stack

| Layer | Technologies |
|-------|-------------|
| **Backend** | Python 3.11, Flask, Celery (5 worker queues + Beat), Gunicorn |
| **Databases** | PostgreSQL, Redis, SQLite (legacy), FAISS |
| **NLP/ML** | XLM-RoBERTa, SpaCy, BGE-M3, PyTorch, scikit-learn |
| **Frontend** | Vanilla JS, Three.js (3D causal graph), Leaflet, Chart.js, PMTiles |
| **Infrastructure** | Nginx, systemd, 7 managed services |
| **Data Sources** | 45+ institutional APIs, 900+ RSS feeds, 8 social platforms, 4 real-time sensor streams |

---

<p align="center">
  <a href="https://ohenrib-jpg.github.io/geopol-analytics-public/methodology.html"><strong>Lire la méthodologie complète &rarr;</strong></a>
</p>

---

## Regulatory Disclaimer

The Trade-Bot is an **experimental speculative methodology** designed to refine the system's cliodynamic analytical framework. **It is not an investment advisory service.**

During its testing phase, the Trade-Bot publishes aggregate performance metrics (hit rate, Sharpe ratio, drawdown) to validate the causal mechanism detection approach. **Individual positions, entry/exit points, and specific trade signals are never disclosed.** All position data is archived internally for methodological audit but does not constitute, and must not be construed as, investment advice, a recommendation, or a solicitation to buy or sell any financial instrument.

Any future integration with real capital markets will be conducted in strict compliance with applicable financial regulations (AMF, ESMA, MiFID II).

---

## About This Project

*This platform was designed, built and maintained by a single developer, a history, geography and geopolitics teacher, as an independent research project (online until 22 December 2026).*

*Contributions, advice, and insights from sociologists, geopolitical analysts, mathematicians, or anyone interested in this work are warmly welcome.*

---

## Licence

**Code visible, droits réservés.** Le code est publié pour être lu et étudié ; toute réutilisation, copie, modification ou redistribution demande l'accord écrit de l'auteur. Voir [LICENSE](LICENSE). Données et composants de tiers, avec leurs licences propres, et fichiers exclus du dépôt public : [NOTICE.md](NOTICE.md).

Contact : Olivier Henri Bellanza / ohenri.b@gmail.com

---

<p align="center">
  <a href="https://ohenrib-jpg.github.io/geopol-analytics-public/methodology.html"><strong>Lire la méthodologie complète &rarr;</strong></a>
</p>
<p align="center">
  <sub>Built with intelligence, not just data.</sub>
</p>
