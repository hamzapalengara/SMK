-- SMK Screener signal platform foundation tables.
-- Designed for Hostinger MySQL compatibility; JSON-like fields use LONGTEXT.

CREATE TABLE IF NOT EXISTS market_context (
    id                  BIGINT AUTO_INCREMENT PRIMARY KEY,
    context_dt          DATETIME     NOT NULL,
    context_date        DATE         NOT NULL,
    timeframe           VARCHAR(20)  NOT NULL,
    market_regime       VARCHAR(30)  NOT NULL,
    volatility_regime   VARCHAR(30)  DEFAULT NULL,
    trend_score         DECIMAL(8,2) DEFAULT NULL,
    breadth_score       DECIMAL(8,2) DEFAULT NULL,
    risk_score          DECIMAL(8,2) DEFAULT NULL,
    news_risk_score     DECIMAL(8,2) DEFAULT NULL,
    summary             TEXT,
    evidence_json       LONGTEXT,
    created_at          DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_market_context (context_dt, timeframe),
    INDEX idx_market_context_date (context_date, timeframe),
    INDEX idx_market_context_regime (market_regime, context_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS feature_snapshots (
    id                  BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol              VARCHAR(50)  NOT NULL,
    feature_dt          DATETIME     NOT NULL,
    feature_date        DATE         NOT NULL,
    timeframe           VARCHAR(20)  NOT NULL,
    feature_set         VARCHAR(80)  NOT NULL,
    features_json       LONGTEXT     NOT NULL,
    quality_flags_json  LONGTEXT,
    created_at          DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_feature_snapshot (symbol, feature_dt, timeframe, feature_set),
    INDEX idx_feature_snapshot_date (feature_date, timeframe, feature_set),
    INDEX idx_feature_snapshot_symbol (symbol, feature_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS signal_candidates (
    id                         BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol                     VARCHAR(50)  NOT NULL,
    strategy_name              VARCHAR(100) NOT NULL,
    strategy_group             VARCHAR(40)  NOT NULL,
    timeframe                  VARCHAR(20)  NOT NULL,
    signal_dt                  DATETIME     NOT NULL,
    signal_date                DATE         NOT NULL,
    direction                  VARCHAR(20)  NOT NULL,
    signal_status              VARCHAR(40)  NOT NULL,
    confidence_score           DECIMAL(8,2) DEFAULT NULL,
    context_adjusted_score     DECIMAL(8,2) DEFAULT NULL,
    institutional_score        DECIMAL(8,2) DEFAULT NULL,
    technical_score            DECIMAL(8,2) DEFAULT NULL,
    relative_score             DECIMAL(8,2) DEFAULT NULL,
    event_score                DECIMAL(8,2) DEFAULT NULL,
    risk_penalty               DECIMAL(8,2) DEFAULT NULL,
    uncertainty_score          DECIMAL(8,2) DEFAULT NULL,
    market_context_id          BIGINT       DEFAULT NULL,
    summary                    TEXT,
    why_now                    TEXT,
    failure_condition          TEXT,
    evidence_json              LONGTEXT,
    created_at                 DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_signal_candidate (symbol, strategy_name, timeframe, signal_dt),
    INDEX idx_signal_date (signal_date, timeframe, signal_status),
    INDEX idx_signal_strategy (strategy_name, signal_date),
    INDEX idx_signal_symbol (symbol, signal_date),
    INDEX idx_signal_confidence (confidence_score, signal_date),
    INDEX idx_signal_context (market_context_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS signal_audit (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol          VARCHAR(50)  NOT NULL,
    strategy_name   VARCHAR(100) NOT NULL,
    audit_dt        DATETIME     NOT NULL,
    audit_date      DATE         GENERATED ALWAYS AS (DATE(audit_dt)) STORED,
    stage_reached   VARCHAR(50)  NOT NULL,
    decision        VARCHAR(30)  NOT NULL,
    reason          TEXT,
    evidence_json   LONGTEXT,
    created_at      DATETIME     DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_signal_audit_date (audit_date, strategy_name, decision),
    INDEX idx_signal_audit_symbol (symbol, audit_date),
    INDEX idx_signal_audit_stage (stage_reached, decision)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
