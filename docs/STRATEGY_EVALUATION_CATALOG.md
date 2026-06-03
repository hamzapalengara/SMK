# Strategy Evaluation Catalog

This document is a pre-implementation research catalog for SMK Screener.
The goal is to define promising signal setups, evaluation order, market-context handling, data requirements, and failure conditions before writing strategy code.

The product goal is decision support, not trade execution.
Signals should be timely, explainable, reproducible, and context-aware.

## Evaluation Philosophy

Strategies should not be implemented as flat chains of hard filters.
A lower-priority condition should not silently eliminate a high-quality setup.

Every strategy should follow this order:

| Stage | Purpose | Output |
|---|---|---|
| 1. Market context | Classify broad regime before interpreting stock behavior. | `market_regime`, `volatility_regime`, `news_risk_score` |
| 2. Sector/theme context | Understand whether the stock is moving with or against its group. | `sector_strength`, `sector_breadth`, `peer_confirmation` |
| 3. Stock eligibility | Remove unusable cases only. | Pass/fail hard rejects |
| 4. Core setup detection | Check the few conditions that define the setup. | `setup_detected`, `setup_stage` |
| 5. Evidence scoring | Score institutional, technical, relative, and event evidence. | Component scores |
| 6. Context adjustment | Adjust thresholds and interpretation by regime. | `context_adjusted_score` |
| 7. Risk and invalidation | Penalize risk without unnecessarily deleting the candidate. | `risk_penalty`, `failure_condition` |
| 8. Signal classification | Emit actionable, watch, warning, or avoid states. | `signal_status`, `confidence_score` |
| 9. AI explanation | Generate user-facing explanation and caveats. | `summary`, `why_now`, `risks` |
| 10. Outcome learning | Later evaluate whether the signal worked and tune strategy thresholds. | `signal_outcomes`, `strategy_performance` |

## Common Condition Priority

| Priority Group | Use For | Examples |
|---|---|---|
| Hard reject | Conditions that make evaluation invalid or unsafe. | Missing essential data, extreme illiquidity, obvious data error, corporate-action distortion. |
| Core setup | Conditions without which the setup does not exist. | Breakout for breakout strategy, reclaim for failed breakdown, delivery build-up for accumulation. |
| Supporting evidence | Signals that improve or weaken confidence. | Sector strength, close position, VWAP, delivery %, relative strength, AI sentiment. |
| Context adjustment | Regime-based reinterpretation. | Panic market lowers close-position requirement for absorption; euphoria penalizes late breakouts. |
| Risk penalty | Risks that reduce confidence but may not kill the setup. | Extended price, nearby resistance, weak market breadth, conflicting news, low liquidity. |
| Uncertainty flag | Evidence reliability and conflict level. | Missing event data, small sample size, conflicting peer/news behavior. |

## Market Context Matrix

Market context is a reusable input to all strategies.

| Market Regime | Detection Inputs | Prefer | Penalize / Avoid | AI / News Role |
|---|---|---|---|---|
| Bullish trending | Nifty above short/medium trend, strong breadth, sector participation, low/moderate volatility. | Sector leader rotation, event confirmation breakout, stealth accumulation breakout, VWAP continuation. | Weak mean-reversion shorts, overextended gap chases. | Identify genuine catalysts and sector themes. |
| Bearish trending | Nifty below trend, weak breadth, sectors below key levels, rising volatility. | Distribution warnings, relative-strength survivors, failed breakout warnings, confirmed absorption only. | Simple breakouts, weak-sector longs. | Separate company-specific positives from broad-risk pressure. |
| Sideways/range | Index trapped in range, mixed breadth, mean-reverting sectors, moderate volatility. | Peer mispricing, failed breakdown/breakout, VWAP reclaim/rejection, range reversals. | Late breakouts without catalyst, low-volume continuation. | Identify whether news can break the range. |
| Panic selling | Broad gap-down, extreme negative breadth, high volatility, market-wide news shock. | Panic absorption, relative-strength survivors, overreaction reversal after confirmation. | Fresh breakout chasing, weak-balance-sheet names, low-liquidity names. | Classify shock as market-wide vs company-specific; estimate materiality. |
| Euphoric / overheated | Excessive breadth, many stocks extended, repeated gap-ups, low fear despite high price extension. | Distribution warnings, exhaustion alerts, selective high-quality continuations. | Late-stage breakout chasing, low-quality momentum. | Detect hype, speculative news, and crowding. |
| Global uncertainty | War/geopolitical shock, global index stress, crude/currency risk, high headline uncertainty. | Defensive relative strength, risk dashboard, absorption only after confirmation. | Aggressive continuation, small-cap illiquidity, unresolved event risk. | Summarize macro event, affected sectors, uncertainty horizon. |
| Earnings/event season | Elevated corporate announcements/results, sector-specific result clusters. | Result-quality AI setups, event confirmation, underreaction/overreaction. | Pure technical signals without event context. | Parse result quality, one-offs, guidance, and market reaction. |

## Advanced AI / Research Layers

These layers should support multiple strategies and should not be embedded inside a single strategy file.

| Layer | Purpose | Strategies Improved |
|---|---|---|
| AI event intelligence | Classify event type, sentiment, materiality, time horizon, affected business drivers, and risk flags. | Event confirmation, underreaction, overreaction, bad-news absorption, result-day quality. |
| Retrieval memory | Compare today's event/setup with similar historical events and outcomes. | Event-driven strategies, peer mispricing, panic absorption. |
| Market narrative engine | Explain current market regime and strategy preferences. | All strategies. |
| Company/sector graph | Model peers, themes, macro sensitivity, and relationships. | Sector rotation, peer mispricing, event impact, relative strength. |
| Outcome/calibration engine | Track forward returns, failures, and confidence reliability. | All strategies. |
| Human feedback | Capture notes such as false positive, good but late, missed threshold. | Threshold tuning and strategy refinement. |

AI should produce structured evidence, not direct trade calls.
The strategy engine should still require market/price/volume confirmation.

## Standard Signal Output

All strategies should output a normalized candidate record.

| Field | Description |
|---|---|
| `symbol` | NSE symbol. |
| `strategy_name` | Machine-readable strategy id. |
| `strategy_group` | `swing`, `intraday`, `event_driven`, `risk_alert`, or `meta`. |
| `timeframe` | `daily`, `5m`, `event`, or mixed. |
| `direction` | `bullish`, `bearish`, `neutral`, `warning`. |
| `signal_status` | `ACTIONABLE`, `WATCH`, `EARLY_BUILDUP`, `CONFIRMATION_PENDING`, `HIGH_RISK`, `AVOID`, `WARNING`. |
| `confidence_score` | Final 0-100 score after context and risk adjustment. |
| `institutional_score` | Delivery, volume, turnover, float absorption, trade count behavior. |
| `technical_score` | Price structure, trend, VWAP, volatility, support/resistance. |
| `relative_score` | Sector, peer, index, and breadth confirmation. |
| `event_score` | News/corporate announcement sentiment and materiality. |
| `risk_penalty` | Total penalty from extension, liquidity, event risk, conflicting evidence. |
| `uncertainty_score` | Evidence uncertainty or conflict level. |
| `historical_precision_estimate` | Later estimate from similar past signals. |
| `similar_case_count` | Number of relevant historical analogs found. |
| `summary` | Plain-English explanation. |
| `why_now` | Why the signal matters today/now. |
| `failure_condition` | Price/data condition that invalidates the setup. |
| `evidence_json` | Raw measurements used in the decision. |

## Strategy Summary Table

| ID | Strategy | Group | Timeframe | Best Market Conditions | Main Data Inputs | Primary Purpose |
|---|---|---|---|---|---|---|
| S01 | Institutional Activity Composite | Meta | Daily | All regimes | Delivery, volume, turnover, free float, trades | Reusable institutional participation score. |
| S02 | Stealth Accumulation Before Breakout | Swing | Daily | Bullish, sideways, early sector rotation | Daily OHLCV, delivery, free float, sector | Detect quiet accumulation before visible breakout. |
| S03 | Volatility Compression + Institutional Build-Up | Swing | Daily | Sideways, early bullish, post-panic stabilization | Daily OHLCV, delivery, ATR/range | Detect tight bases with rising participation. |
| S04 | Sector Leader Rotation | Swing | Daily | Bullish, sector rotation, recovery from panic | Daily stock/sector/index data, delivery | Find leaders receiving fresh money. |
| S05 | Positive Event Confirmation Breakout | Event-driven swing | Daily/event | Bullish, earnings/event season, sector rotation | Corporate events, news, daily data | Confirm material positive news with price and delivery. |
| S06 | Positive News Underreaction | Event-driven swing | Daily/event | Sideways, early bullish, event season | News/events, sector/peer data, delivery | Find good news not yet priced in. |
| S07 | News Overreaction Mean Reversion | Event-driven swing | Daily/event | Sideways, panic, high volatility | News/events, peer basket, daily data | Detect low-materiality news selloffs. |
| S08 | Delivery Absorption After Bad News | Event-driven swing | Daily/event | Panic, bearish, event season | Negative news, delivery, volume, price reaction | Detect strong-hand absorption during panic. |
| S09 | Peer Mispricing / Relative Value Reversion | Quant swing | Daily | Sideways, panic, sector dislocation | Peer groups, daily returns, events | Identify unjustified divergence from peers. |
| S10 | Distribution Warning | Risk alert | Daily | Euphoric, bearish transition, late-stage rallies | Delivery, volume, price structure, sector | Warn that high activity may be selling, not buying. |
| S11 | Gap Continuation / Fade Classifier | Intraday | 5m + daily | Bullish, bearish, panic, event day | 5m OHLCV, gaps, VWAP, sector breadth, news | Decide whether a gap is likely to continue or fade. |
| S12 | Failed Breakdown / Bear Trap Reversal | Intraday | 5m | Sideways, panic stabilization, bullish recovery | 5m OHLCV, previous lows, VWAP, sector | Detect seller trap and reclaim. |
| S13 | VWAP Reclaim After Weak Open | Intraday | 5m | Sideways, bullish recovery, panic absorption | 5m OHLCV, VWAP, gap, sector | Detect intraday recovery after weak open. |
| S14 | Opening Range Breakout With Confirmation | Intraday | 5m | Bullish/bearish trending, event day | 5m OHLCV, ORH/ORL, VWAP, sector breadth | ORB only when participation confirms. |
| S15 | Late-Day Institutional Push | Intraday / next-day watch | 5m + daily follow-up | Bullish, sector rotation, event day | Last-hour 5m volume, VWAP, close location | Detect possible institutional close activity. |
| S16 | Result-Day AI + Quant Quality | Event-driven swing | Event/daily | Earnings season | Results filings, news, daily data | Classify result quality and price reaction. |

## Detailed Strategy Evaluation Tables

### S01. Institutional Activity Composite

| Aspect | Details |
|---|---|
| Purpose | Reusable institutional participation score for other strategies. Not a standalone signal by default. |
| Data | Daily delivery quantity, delivery %, total traded quantity, turnover, number of trades, free float. |
| Hard rejects | Missing delivery and volume data; illiquid stock below configured turnover floor. |
| Core measures | `avg_delivery_5 / avg_delivery_30`, `avg_volume_5 / avg_volume_30`, delivery % trend, delivery as % of free float, turnover z-score, trade-count z-score. |
| Supporting evidence | Close position, range compression, sector participation. |
| Market context handling | In panic, high delivery with price stabilization is treated as potential absorption; in euphoria, high delivery with weak close is treated as potential distribution. |
| Output | `institutional_score`, `activity_type`: `accumulation`, `absorption`, `distribution`, `neutral`, `unclear`. |
| Failure / caveat | Delivery is a proxy, not direct institutional data; requires price and context confirmation. |

### S02. Stealth Accumulation Before Breakout

| Aspect | Details |
|---|---|
| Purpose | Detect quiet accumulation before a visible breakout. |
| Best regimes | Bullish trending, sideways accumulation, early sector rotation. |
| Avoid / penalize | Panic without stabilization, euphoric overextension, sector collapse. |
| Data | Daily OHLCV, delivery, free float, sector/index returns. |
| Hard rejects | Missing delivery history; very low liquidity; price already extended beyond risk threshold. |
| Core setup | Delivery rising vs 20/30-day baseline; price remains in a base; no large prior run; range/ATR not expanding aggressively. |
| Supporting evidence | Close in upper half of range, delivery % stable/rising, float absorption increasing, sector not weak, repeated support defense. |
| Context adjustment | In bullish regime, lower confirmation threshold; in bearish regime, classify as `WATCH` unless sector-relative strength is strong. |
| Signal status | `EARLY_BUILDUP`, `WATCH`, `ACTIONABLE` after breakout/confirmation. |
| Failure condition | Close below base low or delivery/volume collapses during attempted breakout. |

### S03. Volatility Compression + Institutional Build-Up

| Aspect | Details |
|---|---|
| Purpose | Identify stocks becoming quiet while participation quietly improves. |
| Best regimes | Sideways, early bullish transition, post-panic stabilization. |
| Avoid / penalize | Euphoric market, high-volatility breakdowns, unresolved negative event risk. |
| Data | Daily OHLCV, ATR/range, delivery, volume, sector context. |
| Hard rejects | Insufficient daily history; large one-day event distortion; illiquidity. |
| Core setup | ATR/range compression; price within tight band; delivery or turnover rising. |
| Supporting evidence | Higher lows, close position stable, sector improving, delivery % not falling. |
| Context adjustment | In panic, require evidence of stabilization; in bullish market, allow earlier watch signal. |
| Signal status | `EARLY_BUILDUP`, `WATCH`, `CONFIRMATION_PENDING`. |
| Failure condition | Base breaks downward with high volume or news risk turns materially negative. |

### S04. Sector Leader Rotation

| Aspect | Details |
|---|---|
| Purpose | Find stocks becoming leaders as money rotates into a sector/theme. |
| Best regimes | Bullish, recovery from panic, sector rotation. |
| Avoid / penalize | Broad bearish trend unless stock is a defensive relative-strength survivor. |
| Data | Daily stock returns, sector/index returns, peer breadth, delivery/volume. |
| Hard rejects | Missing sector mapping; thin liquidity. |
| Core setup | Sector outperforming Nifty; stock outperforming sector; delivery/volume expanding. |
| Supporting evidence | Multiple sector peers participating, breakout from base, close near highs, positive event/news. |
| Context adjustment | In bearish market, emit `WATCH` or `RELATIVE_STRENGTH_SURVIVOR` rather than bullish continuation. |
| Signal status | `WATCH`, `ACTIONABLE`, `HIGH_RISK` if extended. |
| Failure condition | Stock loses relative strength or sector breadth weakens sharply. |

### S05. Positive Event Confirmation Breakout

| Aspect | Details |
|---|---|
| Purpose | Confirm material positive news with market behavior. |
| Best regimes | Bullish, event season, sector rotation. |
| Avoid / penalize | Global uncertainty, euphoric gap chase, weak sector confirmation. |
| Data | Corporate announcements, news, AI event score, daily OHLCV, delivery. |
| Hard rejects | AI materiality too low; no price/volume confirmation; event appears speculative or unverified. |
| Core setup | Positive material event plus breakout above event-day high or relevant resistance. |
| Supporting evidence | Volume expansion, delivery increase, sector support, peer sympathy, strong close. |
| Context adjustment | In bullish regime, breakout can be `ACTIONABLE`; in uncertain regime, require stronger confirmation and lower gap risk. |
| Signal status | `CONFIRMATION_PENDING`, `ACTIONABLE`, `HIGH_RISK`. |
| Failure condition | Price closes back below breakout/event level. |

### S06. Positive News Underreaction

| Aspect | Details |
|---|---|
| Purpose | Identify meaningful positive news not yet priced in. |
| Best regimes | Sideways, early bullish, event season. |
| Avoid / penalize | Bearish market with broad de-risking unless stock shows relative strength. |
| Data | News/events, AI materiality, daily price reaction, sector/peer movement, delivery. |
| Hard rejects | Low materiality event; stale news; stock already repriced aggressively. |
| Core setup | AI-positive material event with muted price reaction. |
| Supporting evidence | Sector/peers moving, delivery quietly improving, no negative conflicting news, stock below resistance with room. |
| Context adjustment | In panic, classify as `WATCH` until market stabilizes; in bullish sector rotation, upgrade faster. |
| Signal status | `WATCH`, `CONFIRMATION_PENDING`, `ACTIONABLE` after confirmation. |
| Failure condition | No volume/delivery confirmation within 1-3 sessions or negative follow-up news. |

### S07. News Overreaction Mean Reversion

| Aspect | Details |
|---|---|
| Purpose | Detect sharp selloffs caused by low/temporary materiality news. |
| Best regimes | Sideways, panic, high-volatility event days after stabilization. |
| Avoid / penalize | True structural negative news, sector-wide fundamental breakdown. |
| Data | News/events, AI materiality, daily/intraday price reaction, peer basket, delivery. |
| Hard rejects | High-materiality negative event; governance/fraud/dilution risk; peer group also collapsing for valid reason. |
| Core setup | Negative sentiment but low materiality; abnormal price drop vs volatility and peers. |
| Supporting evidence | Delivery absorption, reclaim of support/VWAP, close off lows, peers stable. |
| Context adjustment | In panic, require relative strength and stabilization; in normal market, allow earlier watch. |
| Signal status | `WATCH`, `PANIC_ABSORPTION`, `ACTIONABLE` only after reclaim/hold. |
| Failure condition | Second-day breakdown with volume and confirmed material negative news. |

### S08. Delivery Absorption After Bad News

| Aspect | Details |
|---|---|
| Purpose | Detect strong-hand absorption when bad news triggers selling. |
| Best regimes | Panic, bearish, event season, high-volatility days. |
| Avoid / penalize | Severe company-specific negative event with structural impact. |
| Data | Negative news/event score, daily delivery/volume/turnover, intraday stabilization if available. |
| Hard rejects | AI materiality high negative with long-term impact; price continues freefall without stabilization. |
| Core setup | Negative event plus high delivery/turnover and price stabilization or close off lows. |
| Supporting evidence | Stock outperforms sector during selloff, next-day low holds, VWAP reclaim, no follow-up bad news. |
| Context adjustment | In broad panic, high delivery plus relative strength is meaningful; in normal market, high delivery after bad news may indicate exit/distribution. |
| Signal status | `PANIC_ABSORPTION`, `WATCH`, `CONFIRMATION_PENDING`. |
| Failure condition | Close below event-day low with high volume. |

### S09. Peer Mispricing / Relative Value Reversion

| Aspect | Details |
|---|---|
| Purpose | Identify unjustified divergence from comparable stocks. |
| Best regimes | Sideways, panic dislocation, sector rotation. |
| Avoid / penalize | Company-specific fundamental news explaining divergence. |
| Data | Peer groups, daily returns, sector map, events/news, delivery stabilization. |
| Hard rejects | No valid peer group; AI finds material reason for underperformance; liquidity too low. |
| Core setup | Stock underperforms or outperforms peer median by statistically abnormal amount. |
| Supporting evidence | No major news justification, delivery stabilizes, price stops making lower lows, peer trend supportive. |
| Context adjustment | In panic, widen thresholds; in sideways market, mean-reversion thresholds can be tighter. |
| Signal status | `WATCH`, `MEAN_REVERSION_CANDIDATE`, `HIGH_RISK`. |
| Failure condition | Peer basket also breaks down or new valid negative event appears. |

### S10. Distribution Warning

| Aspect | Details |
|---|---|
| Purpose | Warn when high delivery/volume may be selling pressure instead of accumulation. |
| Best regimes | Euphoric, bearish transition, late-stage rallies. |
| Avoid / penalize | Panic absorption cases where stock closes strong and outperforms peers. |
| Data | Daily delivery, volume, close position, failed breakout, sector weakness. |
| Hard rejects | None; this is a warning/risk strategy, not a long setup. |
| Core setup | Delivery/volume spike with weak close or failed breakout/rejection. |
| Supporting evidence | Close near low, upper wick, repeated resistance failure, sector weakening, negative event. |
| Context adjustment | In euphoria, warning threshold lowers; in panic, require company-specific weakness before classifying as distribution. |
| Signal status | `WARNING`, `AVOID`, `HIGH_RISK`. |
| Failure condition | Price reclaims resistance with strong close, sector support, and positive delivery confirmation. |

### S11. Gap Continuation / Fade Classifier

| Aspect | Details |
|---|---|
| Purpose | Classify whether a gap is likely to continue or fade. |
| Best regimes | Bullish, bearish, panic, event days. |
| Avoid / penalize | Extremely illiquid names; gaps caused by unreliable data. |
| Data | 5m OHLCV, previous close, previous high/low, VWAP, sector breadth, news/events. |
| Hard rejects | Missing first 15-30 minutes; extreme gap beyond risk threshold unless event-backed. |
| Core setup | Gap with early structure: hold/fail VWAP, ORH/ORL behavior, volume confirmation. |
| Supporting evidence | Sector breadth, news materiality, relative strength, opening volume, previous-day levels. |
| Context adjustment | In bullish market, positive gaps with sector support can continue; in euphoria, penalize overextended gaps; in panic, negative gaps may fade after absorption. |
| Signal status | `GAP_CONTINUATION`, `GAP_FADE_WATCH`, `HIGH_RISK`. |
| Failure condition | Opposite side of opening range breaks or VWAP behavior flips. |

### S12. Failed Breakdown / Bear Trap Reversal

| Aspect | Details |
|---|---|
| Purpose | Detect seller trap when stock breaks support and quickly reclaims it. |
| Best regimes | Sideways, panic stabilization, bullish recovery. |
| Avoid / penalize | Strong bearish trend with broad sector collapse. |
| Data | 5m OHLCV, previous low, opening range low, VWAP, sector context. |
| Hard rejects | No reclaim; severe negative news; sector collapse without stabilization. |
| Core setup | Price breaks key support, then reclaims support/VWAP with volume. |
| Supporting evidence | Higher low after reclaim, sector stabilizes, broad market improves, delivery absorption later confirms. |
| Context adjustment | In panic, require extra confirmation; in sideways market, faster classification is acceptable. |
| Signal status | `WATCH`, `ACTIONABLE`, `HIGH_RISK`. |
| Failure condition | Price loses reclaimed level again. |

### S13. VWAP Reclaim After Weak Open

| Aspect | Details |
|---|---|
| Purpose | Capture intraday recovery after weak open when supply is absorbed. |
| Best regimes | Sideways, bullish recovery, panic absorption. |
| Avoid / penalize | Strong bearish trend, severe company-specific news. |
| Data | 5m OHLCV, VWAP, gap %, sector/index move. |
| Hard rejects | No VWAP reclaim; continuous lower lows; negative high-materiality event. |
| Core setup | Weak open or gap down, stabilization, higher low, reclaim VWAP. |
| Supporting evidence | Reclaim volume, stock stronger than sector, previous low defended, news not structurally negative. |
| Context adjustment | In bullish market, lower confirmation threshold; in panic, require hold above VWAP for multiple bars. |
| Signal status | `WATCH`, `ACTIONABLE`, `CONFIRMATION_PENDING`. |
| Failure condition | Close back below VWAP or break intraday higher-low structure. |

### S14. Opening Range Breakout With Confirmation

| Aspect | Details |
|---|---|
| Purpose | Use ORB only when participation and context confirm. |
| Best regimes | Bullish/bearish trending, event day, sector rotation. |
| Avoid / penalize | Sideways market without catalyst, euphoria after large gap, low-volume fakeouts. |
| Data | 5m OHLCV, opening range, VWAP, sector breadth, relative strength. |
| Hard rejects | Missing opening bars; volume below threshold; price already too extended from VWAP. |
| Core setup | Close outside opening range in signal direction. |
| Supporting evidence | Volume expansion, VWAP alignment, sector breadth, relative strength, event catalyst. |
| Context adjustment | In sideways market, require stronger volume/catalyst; in trending market, allow standard thresholds. |
| Signal status | `ACTIONABLE`, `WATCH`, `HIGH_RISK`. |
| Failure condition | Close back inside opening range. |

### S15. Late-Day Institutional Push

| Aspect | Details |
|---|---|
| Purpose | Detect unusual closing activity that may matter next day. |
| Best regimes | Bullish, sector rotation, event day, recovery. |
| Avoid / penalize | Late panic liquidation, high-risk global uncertainty. |
| Data | 5m OHLCV, last 30-45 minute volume, VWAP, close location, daily context. |
| Hard rejects | No late volume anomaly; weak close; data missing near close. |
| Core setup | Last 30-45 minute volume surge with price closing near high and above VWAP. |
| Supporting evidence | Breaks day resistance, sector strength, positive event, next-day opening hold. |
| Context adjustment | In bearish market, classify as `WATCH` unless sector/stock relative strength is exceptional. |
| Signal status | `NEXT_DAY_WATCH`, `ACTIONABLE_AFTER_CONFIRMATION`, `HIGH_RISK`. |
| Failure condition | Next day opens weak and loses previous close/VWAP. |

### S16. Result-Day AI + Quant Quality

| Aspect | Details |
|---|---|
| Purpose | Combine AI result interpretation with actual market reaction. |
| Best regimes | Earnings season, event-heavy periods. |
| Avoid / penalize | Results unavailable or incomplete; unclear accounting/corporate action distortions. |
| Data | Results announcements, investor presentation if available, news, daily/intraday price, delivery. |
| Hard rejects | AI cannot parse result; event stale; material data missing. |
| Core setup | AI classifies result quality and market reaction differs meaningfully from quality or confirms it. |
| Supporting evidence | Revenue, margins, debt, cash flow, guidance, one-offs, peer reaction, delivery/volume. |
| Context adjustment | In bearish/global-risk regime, good results may be underreaction watches; in bullish regime, good results can confirm continuation faster. |
| Signal status | `GOOD_RESULT_CONFIRMED`, `GOOD_RESULT_IGNORED`, `BAD_RESULT_ABSORBED`, `BAD_RESULT_DISTRIBUTION`. |
| Failure condition | Follow-up price/volume contradicts result classification or management clarification changes interpretation. |

## Suggested Initial Build Priority

| Priority | Strategy | Reason |
|---|---|---|
| 1 | Institutional Activity Composite | Reusable across almost every setup. |
| 2 | Market Context Engine | Prevents context-blind signals. |
| 3 | Stealth Accumulation Before Breakout | Uses existing daily delivery/volume data. |
| 4 | Sector Leader Rotation | Adds relative context to reduce false positives. |
| 5 | Distribution Warning | Helps avoid misreading high volume as bullish. |
| 6 | News/Event AI Classifier | Enables event-driven setups and context explanations. |
| 7 | Delivery Absorption After Bad News | Combines institutional proxy and AI materiality. |
| 8 | VWAP Reclaim / Failed Breakdown | Adds practical intraday signal capture from 5m data. |

## Open Research Questions

| Question | Why It Matters |
|---|---|
| What liquidity universe should each strategy use? | Small/mid/large caps need different thresholds. |
| Should delivery baselines be 20, 30, or regime-adaptive? | Avoid stale baselines in volatile markets. |
| How should free-float absorption be normalized by cap bucket? | Same delivery % means different things across stocks. |
| How should AI materiality be calibrated? | Avoid overreacting to noisy headlines. |
| What minimum confirmation is needed in panic markets? | Panic can produce both great reversals and severe breakdowns. |
| Should frontend show `WATCH` candidates by default? | Prevents hiding early high-quality setups. |
| How do we measure missed signals? | Needed to tune hard rejects vs scoring penalties. |
