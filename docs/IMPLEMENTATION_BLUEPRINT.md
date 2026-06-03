# Implementation Blueprint

This blueprint converts the strategy catalog into an implementation plan.
The goal is to build a scalable signal platform where data ingestion, features, strategy evaluation, APIs, and frontend views stay separate.

The application is a signal and market-intelligence dashboard. It does not place trades.

## Target Flow

```text
Base data
  -> Feature builders
  -> Market context engine
  -> Strategy runner
  -> Standard signal tables
  -> API
  -> Generic frontend signal views
```

No strategy should write directly to frontend-specific structures.
No frontend code should contain strategy logic.

## Backend Layers

| Layer | Path | Responsibility |
|---|---|---|
| Core | `backend/core/` | Shared DB, config, logging, dates, symbol universe helpers. |
| Base data | `backend/base/` | Fetch and store raw/normalized daily, 5m, reference, and event data. |
| Features | `backend/features/` | Reusable calculations from base tables. |
| Context | `backend/context/` | Market, sector, volatility, breadth, and news-risk regimes. |
| Strategies | `backend/strategies/` | Individual setup evaluators. |
| Signals | `backend/signals/` | Registry, runner, scoring, persistence, audit trail. |
| AI intelligence | `backend/ai/` | Event classification, materiality scoring, market narrative, signal explanations. |
| Retrieval memory | `backend/retrieval/` | Similar past events, embeddings, historical analogs, company memory. |
| Research | `backend/research/` | Outcomes, calibration, near-miss analysis, feedback loops. |
| Graph | `backend/graph/` | Company/sector/peer/theme relationships. |
| API | `api/` | Read-only JSON/CSV endpoints for app and external tools. |
| Frontend | `webapp/` | Generic signal feed, filters, drilldowns, and evidence display. |

## Proposed Backend Tree

```text
backend/
  core/
    config.py
    db.py
    logging.py
    dates.py
    symbols.py

  features/
    daily/
      institutional_activity.py
      price_structure.py
      relative_strength.py
      sector_breadth.py
    intraday/
      vwap.py
      opening_range.py
      gap_context.py
      intraday_liquidity.py
    events/
      event_features.py
      sentiment_features.py

  context/
    market_context.py
    sector_context.py
    news_context.py

  ai/
    event_classifier.py
    materiality_scorer.py
    market_narrative.py
    signal_explainer.py

  retrieval/
    embeddings.py
    event_memory.py
    similar_cases.py

  research/
    outcomes.py
    calibration.py
    near_miss_analysis.py
    feedback.py

  graph/
    company_graph.py
    peer_graph.py
    sector_graph.py
    theme_graph.py

  strategies/
    base.py
    swing/
      stealth_accumulation.py
      volatility_compression.py
      sector_leader_rotation.py
      distribution_warning.py
    intraday/
      vwap_reclaim.py
      failed_breakdown.py
      opening_range_confirmed.py
    event_driven/
      positive_event_confirmation.py
      delivery_absorption_after_bad_news.py

  signals/
    registry.py
    runner.py
    scoring.py
    persistence.py
    audit.py
```

The current `backend/base/` and `backend/derived/` folders can coexist during migration.
New reusable modules should go into `core/`, `features/`, `context/`, `strategies/`, and `signals/`.
AI, retrieval, graph, and research modules should be platform layers used by multiple strategies, not one-off code inside individual strategies.

## Database Tables

### Existing Base Tables

| Table | Current Role | Keep / Change |
|---|---|---|
| `nse_bhav_data` | Daily OHLCV, delivery, turnover. | Keep as source of truth for daily data. |
| `intraday_ohlcv` | 5-minute OHLCV bars. | Keep as source of truth for intraday data. |
| `stock_master` | Free float and tracked stock metadata. | Keep. |
| `nse_index_map` | Sector and index bucket mapping. | Keep, later improve sector normalization. |
| `stock_news` | News summaries and sentiment. | Keep, later extend with event intelligence fields. |

### New Table: `market_context`

One row per market date and optional intraday snapshot.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `context_dt` | DATETIME | Date/time of context snapshot. |
| `context_date` | DATE | Trading date. |
| `timeframe` | VARCHAR | `daily`, `intraday`. |
| `market_regime` | VARCHAR | `bullish`, `bearish`, `sideways`, `panic`, `euphoric`, `uncertain`. |
| `volatility_regime` | VARCHAR | `low`, `normal`, `high`, `extreme`. |
| `trend_score` | DECIMAL | 0-100. |
| `breadth_score` | DECIMAL | 0-100. |
| `risk_score` | DECIMAL | 0-100 broad risk. |
| `news_risk_score` | DECIMAL | 0-100 AI/news event risk. |
| `summary` | TEXT | Human-readable regime explanation. |
| `evidence_json` | JSON/TEXT | Raw metrics. |
| `created_at` | DATETIME | |

### New Table: `feature_snapshots`

Reusable features per symbol/date/timeframe.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `symbol` | VARCHAR | |
| `feature_dt` | DATETIME | |
| `feature_date` | DATE | |
| `timeframe` | VARCHAR | `daily`, `5m`, `event`. |
| `feature_set` | VARCHAR | `institutional_activity`, `price_structure`, etc. |
| `features_json` | JSON/TEXT | Feature values. |
| `quality_flags_json` | JSON/TEXT | Missing data, low liquidity, corporate action caveats. |
| `created_at` | DATETIME | |

This table lets us inspect exactly what a strategy saw when it produced or rejected a signal.

### New Table: `signal_candidates`

One normalized output table for all strategies.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `symbol` | VARCHAR | |
| `strategy_name` | VARCHAR | Machine-readable id. |
| `strategy_group` | VARCHAR | `swing`, `intraday`, `event_driven`, `risk_alert`, `meta`. |
| `timeframe` | VARCHAR | `daily`, `5m`, `event`, `mixed`. |
| `signal_dt` | DATETIME | Signal time. |
| `signal_date` | DATE | Trading date. |
| `direction` | VARCHAR | `bullish`, `bearish`, `neutral`, `warning`. |
| `signal_status` | VARCHAR | `ACTIONABLE`, `WATCH`, `EARLY_BUILDUP`, `CONFIRMATION_PENDING`, `HIGH_RISK`, `AVOID`, `WARNING`. |
| `confidence_score` | DECIMAL | 0-100 final score. |
| `context_adjusted_score` | DECIMAL | Score after market regime adjustment. |
| `institutional_score` | DECIMAL | 0-100. |
| `technical_score` | DECIMAL | 0-100. |
| `relative_score` | DECIMAL | 0-100. |
| `event_score` | DECIMAL | 0-100. |
| `risk_penalty` | DECIMAL | 0-100. |
| `market_context_id` | BIGINT | Nullable FK/reference. |
| `summary` | TEXT | Plain-English explanation. |
| `why_now` | TEXT | Why this candidate matters now. |
| `failure_condition` | TEXT | Invalidation condition. |
| `evidence_json` | JSON/TEXT | Measurements and condition results. |
| `created_at` | DATETIME | |

Suggested unique key:

```text
(symbol, strategy_name, timeframe, signal_dt)
```

### New Table: `signal_audit`

Stores rejected and near-miss candidates for research.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `symbol` | VARCHAR | |
| `strategy_name` | VARCHAR | |
| `audit_dt` | DATETIME | |
| `stage_reached` | VARCHAR | `hard_reject`, `core_setup`, `scoring`, `risk`, `emitted`. |
| `decision` | VARCHAR | `rejected`, `near_miss`, `emitted`. |
| `reason` | TEXT | Main reason. |
| `evidence_json` | JSON/TEXT | Condition values. |
| `created_at` | DATETIME | |

This is important for tuning. It helps answer: "Did we miss a good signal because a low-priority condition was too strict?"

### Future Table: `event_intelligence`

AI-enriched corporate announcements/news.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `symbol` | VARCHAR NULL | Null for market-wide news. |
| `event_dt` | DATETIME | |
| `source` | VARCHAR | NSE, BSE, RSS, news provider. |
| `event_type` | VARCHAR | result, order win, regulation, litigation, pledge, rating, macro, etc. |
| `sentiment` | VARCHAR | positive, negative, neutral, mixed. |
| `materiality_score` | DECIMAL | 0-100. |
| `time_horizon` | VARCHAR | intraday, short_swing, medium_term, structural. |
| `affected_drivers_json` | JSON/TEXT | Revenue, margin, debt, governance, demand, regulation. |
| `summary` | TEXT | AI summary. |
| `risk_flags_json` | JSON/TEXT | Governance, dilution, uncertainty, rumor, low confidence. |
| `raw_url` | TEXT | |
| `created_at` | DATETIME | |

### Future Table: `event_embeddings`

Embeddings for corporate announcements, news, summaries, and result commentary.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `event_intelligence_id` | BIGINT | Reference to enriched event. |
| `symbol` | VARCHAR NULL | |
| `embedding_model` | VARCHAR | Model used to generate vector. |
| `embedding_vector` | BLOB/TEXT | Storage format depends on DB/vector approach. |
| `embedding_text_hash` | VARCHAR | Deduplication. |
| `created_at` | DATETIME | |

If MySQL vector search is not practical, embeddings can initially be stored externally or in a separate local index.

### Future Table: `similar_event_cases`

Stores retrieved historical analogs for an event or signal.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `source_event_id` | BIGINT | Current event. |
| `matched_event_id` | BIGINT | Historical similar event. |
| `symbol` | VARCHAR | Current symbol. |
| `matched_symbol` | VARCHAR | Historical/peer symbol. |
| `similarity_score` | DECIMAL | Semantic/context similarity. |
| `outcome_1d` | DECIMAL | Historical post-event return. |
| `outcome_3d` | DECIMAL | |
| `outcome_5d` | DECIMAL | |
| `outcome_10d` | DECIMAL | |
| `notes` | TEXT | Explanation of similarity. |
| `created_at` | DATETIME | |

### Future Table: `market_narratives`

AI-generated daily/intraday market narrative.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `narrative_dt` | DATETIME | |
| `context_date` | DATE | |
| `timeframe` | VARCHAR | `daily`, `intraday`. |
| `headline` | VARCHAR | Short regime label. |
| `summary` | TEXT | Market explanation. |
| `preferred_strategies_json` | JSON/TEXT | Strategies favored by current context. |
| `avoid_strategies_json` | JSON/TEXT | Strategies to penalize. |
| `affected_sectors_json` | JSON/TEXT | Sector/theme impact. |
| `evidence_json` | JSON/TEXT | Breadth, indices, news, volatility. |
| `created_at` | DATETIME | |

### Future Table: `signal_outcomes`

Stores forward outcomes for emitted signals.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `signal_candidate_id` | BIGINT | |
| `symbol` | VARCHAR | |
| `strategy_name` | VARCHAR | |
| `outcome_date` | DATE | |
| `return_1d` | DECIMAL | Forward return after signal. |
| `return_3d` | DECIMAL | |
| `return_5d` | DECIMAL | |
| `return_10d` | DECIMAL | |
| `max_favorable_5d` | DECIMAL | Best move after signal. |
| `max_adverse_5d` | DECIMAL | Worst move after signal. |
| `failure_triggered` | TINYINT | Whether failure condition triggered. |
| `outcome_label` | VARCHAR | `worked`, `failed`, `early`, `late`, `mixed`, `unknown`. |
| `created_at` | DATETIME | |

### Future Table: `signal_feedback`

Human-in-the-loop labels for improving the system.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `signal_candidate_id` | BIGINT | |
| `label` | VARCHAR | `interesting`, `ignore`, `false_positive`, `good_but_late`, `missed_threshold`, etc. |
| `notes` | TEXT | User/research notes. |
| `created_at` | DATETIME | |

### Future Table: `strategy_performance`

Aggregated strategy quality by regime, sector, timeframe, and status.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `strategy_name` | VARCHAR | |
| `market_regime` | VARCHAR | |
| `timeframe` | VARCHAR | |
| `sample_size` | INT | |
| `precision_estimate` | DECIMAL | Historical success estimate. |
| `avg_return_5d` | DECIMAL | |
| `avg_adverse_5d` | DECIMAL | |
| `calibration_bucket` | VARCHAR | Confidence bucket. |
| `updated_at` | DATETIME | |

### Future Table: `company_relationships`

Relationship graph for peers, sectors, themes, supply-chain exposure, and macro sensitivities.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGINT PK | |
| `symbol` | VARCHAR | |
| `related_symbol` | VARCHAR NULL | Null for macro/theme relationships. |
| `relationship_type` | VARCHAR | `peer`, `sector`, `theme`, `supplier`, `customer`, `macro_sensitive`. |
| `relationship_value` | VARCHAR | Theme or macro variable if applicable. |
| `weight` | DECIMAL | Strength/confidence of relationship. |
| `source` | VARCHAR | Manual, exchange data, AI, external dataset. |
| `created_at` | DATETIME | |

## Feature Modules

### Daily Institutional Activity Features

Module: `backend/features/daily/institutional_activity.py`

| Feature | Description |
|---|---|
| `avg_delivery_5`, `avg_delivery_20`, `avg_delivery_30` | Rolling delivery baselines. |
| `delivery_ratio_5_30` | Short-term delivery vs baseline. |
| `avg_volume_5`, `avg_volume_20`, `avg_volume_30` | Rolling volume baselines. |
| `volume_ratio_5_30` | Short-term volume vs baseline. |
| `delivery_pct_ratio` | Delivery % trend vs baseline. |
| `float_delivery_pct` | Delivery as % of free float. |
| `turnover_zscore` | Turnover anomaly. |
| `trade_count_zscore` | Number-of-trades anomaly. |
| `activity_type` | accumulation, absorption, distribution, neutral, unclear. |

### Daily Price Structure Features

Module: `backend/features/daily/price_structure.py`

| Feature | Description |
|---|---|
| `close_position` | Position of close inside daily range. |
| `atr_5`, `atr_14`, `atr_20` | Range/volatility measures. |
| `atr_compression_ratio` | Recent range vs longer baseline. |
| `base_tightness` | Price range compression over N days. |
| `pct_change_5d`, `pct_change_20d` | Extension / momentum. |
| `support_level`, `resistance_level` | Recent structural levels. |
| `breakout_distance_pct` | Distance from breakout/resistance level. |

### Relative Strength Features

Module: `backend/features/daily/relative_strength.py`

| Feature | Description |
|---|---|
| `stock_return_5d` | Stock short-term return. |
| `sector_return_5d` | Sector return. |
| `nifty_return_5d` | Index return. |
| `rs_vs_sector` | Stock minus sector. |
| `rs_vs_index` | Stock minus index. |
| `peer_percentile` | Rank inside peer/sector group. |
| `peer_divergence_zscore` | Divergence from peer basket. |

### Intraday Features

Modules: `backend/features/intraday/`

| Feature Set | Description |
|---|---|
| `vwap.py` | VWAP, distance from VWAP, reclaim/rejection state. |
| `opening_range.py` | ORH/ORL, break/reclaim status, close back inside range. |
| `gap_context.py` | Gap %, gap vs ATR, gap type, event-backed gap flag. |
| `intraday_liquidity.py` | 5m volume ratio, late-day volume, first-bar volume, time-of-day normalization. |

### Event Features

Modules: `backend/features/events/`

| Feature | Description |
|---|---|
| `event_type` | Result, order, regulatory, macro, management, governance, etc. |
| `sentiment` | positive, negative, neutral, mixed. |
| `materiality_score` | AI-estimated practical importance. |
| `reaction_mismatch` | Price reaction vs AI materiality. |
| `event_age_bars` | Bars/days since event. |
| `affected_drivers` | Revenue, margin, debt, demand, regulation, governance. |

## AI Intelligence Layer

AI should improve context and explanation, not directly create unconfirmed buy/sell signals.

### Event Classifier

Module: `backend/ai/event_classifier.py`

Inputs:

- NSE/BSE corporate announcements.
- News items.
- Result summaries.
- Existing company and sector context.

Outputs:

| Output | Purpose |
|---|---|
| `event_type` | Classify result, order win, regulation, litigation, debt, rating, governance, macro, etc. |
| `sentiment` | Positive, negative, neutral, mixed. |
| `materiality_score` | Practical impact estimate, 0-100. |
| `time_horizon` | Intraday, short swing, medium-term, structural. |
| `affected_drivers` | Revenue, margin, demand, debt, governance, regulation, liquidity. |
| `risk_flags` | Rumor, uncertainty, governance, dilution, one-off, low confidence. |

### Materiality Scorer

Module: `backend/ai/materiality_scorer.py`

Sentiment alone is insufficient.
Materiality should estimate whether the event can actually change market expectations.

Examples:

| Event | Possible Interpretation |
|---|---|
| Positive headline, low materiality | Avoid headline chasing. |
| Neutral filing, high materiality | Potential underreaction. |
| Negative headline, low materiality | Potential overreaction reversal. |
| Negative event, high structural impact | Avoid absorption/reversal until strong confirmation. |

### Market Narrative Engine

Module: `backend/ai/market_narrative.py`

Creates a daily/intraday explanation:

```text
Market regime: panic selling
Reason: broad risk-off move, weak breadth, negative global news.
Preferred strategies: absorption after confirmation, relative-strength survivors.
Avoid: fresh breakouts and low-liquidity momentum.
Affected sectors: banks, metals, oil-sensitive stocks.
```

### Signal Explainer

Module: `backend/ai/signal_explainer.py`

Transforms structured evidence into a user-facing explanation:

- Why this signal exists.
- What supports it.
- What contradicts it.
- What would invalidate it.
- Why the signal status is `WATCH`, `ACTIONABLE`, `WARNING`, etc.

## Retrieval and Similar-Case Memory

Retrieval helps compare today's event/setup with historical analogs.

Module group: `backend/retrieval/`

| Module | Responsibility |
|---|---|
| `embeddings.py` | Generate/store embeddings for event text and summaries. |
| `event_memory.py` | Build searchable company/sector event memory. |
| `similar_cases.py` | Retrieve similar historical events and attach outcome stats. |

Potential use cases:

- Similar order wins in same sector.
- Similar result-day margin expansion.
- Similar regulatory notices.
- Similar panic selloff with low materiality news.
- Similar delivery absorption pattern after negative event.

This enables explanations like:

```text
Similar past events in this sector showed delayed follow-through over 3-5 sessions.
```

## Graph and Relationship Layer

Module group: `backend/graph/`

The graph layer should capture relationships that are hard to infer from one stock's chart.

| Relationship | Example Use |
|---|---|
| Peer group | Peer mispricing and sector-relative ranking. |
| Sector/theme | Rotation detection and theme-based news impact. |
| Macro sensitivity | Crude, USD/INR, rates, global risk sensitivity. |
| Supply/customer links | Event spillover detection. |
| Governance/promoter links | Risk flags and confidence penalties. |

Initial graph can be simple:

```text
symbol -> sector
symbol -> index bucket
symbol -> peer group
symbol -> theme tags
```

Later it can expand to richer relationships.

## Research, Outcomes, and Calibration

Module group: `backend/research/`

The platform should learn which signals are useful.

| Module | Responsibility |
|---|---|
| `outcomes.py` | Calculate forward outcomes for emitted signals. |
| `calibration.py` | Compare confidence scores with actual outcomes. |
| `near_miss_analysis.py` | Inspect rejected and near-miss candidates. |
| `feedback.py` | Store human labels and notes. |

Important principle:

```text
High confidence + high uncertainty may be less useful than moderate confidence + low uncertainty.
```

Future candidate fields:

| Field | Purpose |
|---|---|
| `uncertainty_score` | How reliable/complete is the evidence? |
| `historical_precision_estimate` | Prior success rate for similar strategy/regime/status bucket. |
| `similar_case_count` | Number of historical analogs found. |
| `calibration_bucket` | Whether this confidence score has historically been reliable. |

## Market Context Engine

Module: `backend/context/market_context.py`

Initial regimes:

| Regime | Basic Detection |
|---|---|
| `bullish` | Index above trend, breadth positive, sectors participating. |
| `bearish` | Index below trend, breadth weak, volatility rising. |
| `sideways` | Index range-bound, mixed breadth, mean-reverting sectors. |
| `panic` | Broad gap-down or selloff, extreme negative breadth, high volatility/news risk. |
| `euphoric` | Broad extension, many stocks stretched, repeated gap-ups. |
| `uncertain` | Major macro/geopolitical/event risk with high news uncertainty. |

The context engine should run before strategies and store one row in `market_context`.
Strategies should read the latest relevant context and adjust classification or score.

## Strategy Interface

Each strategy should implement a small common contract.

```python
class Strategy:
    name: str
    group: str
    timeframe: str
    required_feature_sets: list[str]

    def evaluate(self, symbol: str, features: dict, context: dict) -> dict | None:
        ...
```

Returned candidate shape:

```python
{
    "symbol": "ABC",
    "strategy_name": "stealth_accumulation",
    "strategy_group": "swing",
    "timeframe": "daily",
    "direction": "bullish",
    "signal_status": "WATCH",
    "confidence_score": 74,
    "scores": {
        "institutional": 82,
        "technical": 68,
        "relative": 61,
        "event": 20,
        "risk_penalty": 12
    },
    "summary": "Delivery is rising while price remains compressed.",
    "why_now": "The stock has built a 5-day base while delivery ratio moved above baseline.",
    "failure_condition": "Close below recent base low.",
    "evidence": {
        "delivery_ratio_5_30": 1.9,
        "atr_compression_ratio": 0.72,
        "close_position": 0.63
    }
}
```

## Runner Flow

Module: `backend/signals/runner.py`

```text
1. Resolve trading date / current intraday timestamp.
2. Load symbol universe.
3. Build or load market context.
4. Build market narrative when news/context inputs are available.
5. Build feature snapshots for required timeframes.
6. Load event intelligence and similar-case memory when relevant.
7. Load strategy registry.
8. For each strategy:
   a. apply hard rejects
   b. detect core setup
   c. score supporting evidence
   d. adjust for context
   e. apply risk penalty
   f. attach AI/event/retrieval evidence
   g. classify signal status
   h. persist emitted candidates
   i. persist near-miss/rejection audit rows
9. Update outcomes for older signals.
10. Print/log summary by strategy and status.
```

## Frontend Contract

The frontend should consume generic signal records.

Primary views:

| View | Purpose |
|---|---|
| Signal Feed | All latest signals, filterable by status, strategy, timeframe, sector. |
| Strategy Dashboard | Strategy-level counts, hit/miss audit later, active regimes. |
| Symbol Detail | All evidence for one stock: daily features, intraday features, events, signals. |
| Market Context | Current regime, breadth, risk, AI/news summary. |
| Research / Audit | Near misses, rejected candidates, condition diagnostics. |
| Similar Cases | Historical analogs and post-event outcomes for selected signal/event. |

Frontend should not need new rendering logic for every strategy.
It should render:

```text
strategy name
status
confidence
scores
summary
why now
failure condition
evidence key-value table
```

## MVP Implementation Sequence

### Phase 1: Foundation

| Step | Deliverable |
|---|---|
| 1 | Create `backend/core/db.py`, `config.py`, `logging.py`. |
| 2 | Create DB migrations for `market_context`, `feature_snapshots`, `signal_candidates`, `signal_audit`. |
| 3 | Create `signals/persistence.py` for normalized signal writes. |
| 4 | Create `signals/registry.py` and `signals/runner.py`. |

### Phase 2: Daily Features

| Step | Deliverable |
|---|---|
| 1 | `institutional_activity.py` feature builder. |
| 2 | `price_structure.py` feature builder. |
| 3 | `relative_strength.py` basic sector/index comparisons. |
| 4 | Save snapshots to `feature_snapshots`. |

### Phase 3: Context

| Step | Deliverable |
|---|---|
| 1 | Basic daily market context: bullish, bearish, sideways, panic, euphoric. |
| 2 | Store context row in `market_context`. |
| 3 | Show context through API. |

### Phase 4: First Strategies

Implement in this order:

| Order | Strategy | Reason |
|---|---|---|
| 1 | Institutional Activity Composite | Reusable base score. |
| 2 | Stealth Accumulation Before Breakout | Uses existing daily data and validates full flow. |
| 3 | Distribution Warning | Prevents bullish misread of high activity. |
| 4 | Sector Leader Rotation | Adds relative context. |

### Phase 5: API and Frontend

| Step | Deliverable |
|---|---|
| 1 | Add `/api/nse.php?type=signal_candidates&format=json`. |
| 2 | Add `/api/nse.php?type=market_context&format=json`. |
| 3 | Build generic signal card/table in frontend. |
| 4 | Build evidence drawer/detail panel. |

### Phase 6: AI/Event Layer

| Step | Deliverable |
|---|---|
| 1 | Extend news fetcher into event intelligence pipeline. |
| 2 | Add `event_intelligence` table. |
| 3 | Implement positive event confirmation and bad-news absorption strategies. |
| 4 | Add AI signal explanations to generic signal detail view. |

### Phase 7: Retrieval, Outcomes, and Calibration

| Step | Deliverable |
|---|---|
| 1 | Add `signal_outcomes` and forward-return updater. |
| 2 | Add `signal_feedback` for human labels. |
| 3 | Add similar-event retrieval prototype for event-driven setups. |
| 4 | Add strategy performance/calibration summaries. |

### Phase 8: Intraday Strategies

| Step | Deliverable |
|---|---|
| 1 | VWAP, opening range, gap context, intraday liquidity features. |
| 2 | VWAP reclaim strategy. |
| 3 | Failed breakdown strategy. |
| 4 | Opening range confirmation strategy. |

## Acceptance Checks Before Strategy Code

Before implementing any strategy, confirm:

| Check | Reason |
|---|---|
| Signal output schema is final enough. | Avoid frontend/API churn. |
| Market context enum is agreed. | Avoid context-blind signals. |
| `WATCH` and near-miss candidates will be stored. | Prevent missed-signal blindness. |
| Hard rejects are minimal and explicit. | Avoid losing quality setups due to minor conditions. |
| Every strategy has a failure condition. | Makes signals actionable as decision support. |
| Frontend can render any generic signal. | Prevents per-strategy UI clutter. |
| AI outputs are structured and stored. | Avoids untraceable one-off summaries. |
| Similar-case and outcome layers are planned. | Enables future calibration without rework. |

## What Not To Do

- Do not add a new frontend view for every strategy.
- Do not create one database table per strategy unless absolutely necessary.
- Do not hard-filter away candidates based on low-priority context.
- Do not let AI sentiment directly create a signal without market confirmation.
- Do not mix feature calculation, strategy logic, persistence, and rendering in one file.
- Do not use AI as an unverified signal generator.
- Do not discard near-miss candidates without audit records.

## Immediate Next Build Task

Start with Phase 1:

```text
backend/core/
backend/signals/
scripts/migrations/
```

Then implement the normalized tables and persistence before adding the first strategy.
