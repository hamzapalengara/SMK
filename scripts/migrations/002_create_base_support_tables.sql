-- SMK Screener base-layer support tables.
-- These tables complement existing base tables:
--   nse_bhav_data, intraday_ohlcv, stock_master, nse_index_map, stock_news.

CREATE TABLE IF NOT EXISTS data_load_runs (
    id               BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id           VARCHAR(80)  NOT NULL,
    pipeline_name    VARCHAR(100) NOT NULL,
    layer_name       VARCHAR(40)  NOT NULL DEFAULT 'base',
    source_name      VARCHAR(100) DEFAULT NULL,
    timeframe        VARCHAR(20)  DEFAULT NULL,
    target_date      DATE         DEFAULT NULL,
    started_at       DATETIME     NOT NULL,
    finished_at      DATETIME     DEFAULT NULL,
    status           VARCHAR(30)  NOT NULL,
    rows_fetched     BIGINT       DEFAULT NULL,
    rows_inserted    BIGINT       DEFAULT NULL,
    rows_updated     BIGINT       DEFAULT NULL,
    error_message    TEXT,
    metadata_json    LONGTEXT,
    created_at       DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_data_load_run (run_id),
    INDEX idx_data_load_pipeline (pipeline_name, target_date),
    INDEX idx_data_load_status (status, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS trading_calendar (
    trade_date        DATE        NOT NULL,
    exchange          VARCHAR(20) NOT NULL DEFAULT 'NSE',
    is_trading_day    TINYINT(1)  NOT NULL DEFAULT 1,
    session_type      VARCHAR(30) DEFAULT 'regular',
    open_time         TIME        DEFAULT NULL,
    close_time        TIME        DEFAULT NULL,
    holiday_name      VARCHAR(200) DEFAULT NULL,
    daily_data_status VARCHAR(30) DEFAULT NULL,
    intraday_status   VARCHAR(30) DEFAULT NULL,
    source            VARCHAR(100) DEFAULT NULL,
    updated_at        DATETIME    DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (trade_date, exchange),
    INDEX idx_trading_calendar_status (is_trading_day, daily_data_status, intraday_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS market_index_ohlcv (
    index_symbol   VARCHAR(50) NOT NULL,
    timeframe      VARCHAR(10) NOT NULL,
    dt             DATETIME    NOT NULL,
    trade_date     DATE        NOT NULL,
    open_price     DECIMAL(14,4) DEFAULT NULL,
    high_price     DECIMAL(14,4) DEFAULT NULL,
    low_price      DECIMAL(14,4) DEFAULT NULL,
    close_price    DECIMAL(14,4) DEFAULT NULL,
    volume         BIGINT        DEFAULT NULL,
    turnover       DECIMAL(18,4) DEFAULT NULL,
    source         VARCHAR(100)  DEFAULT NULL,
    inserted_at    DATETIME      DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (index_symbol, timeframe, dt),
    INDEX idx_market_index_date (trade_date, timeframe),
    INDEX idx_market_index_symbol_date (index_symbol, trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS symbol_universe_membership (
    id             BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol         VARCHAR(50)  NOT NULL,
    universe_name  VARCHAR(80)  NOT NULL,
    index_label    VARCHAR(20)  DEFAULT NULL,
    sector         VARCHAR(120) DEFAULT NULL,
    effective_from DATE         DEFAULT NULL,
    effective_to   DATE         DEFAULT NULL,
    is_active      TINYINT(1)   NOT NULL DEFAULT 1,
    source         VARCHAR(100) DEFAULT NULL,
    metadata_json  LONGTEXT,
    updated_at     DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_symbol_universe_period (symbol, universe_name, effective_from, is_active),
    INDEX idx_symbol_universe_name (universe_name, is_active),
    INDEX idx_symbol_universe_symbol (symbol, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS corporate_announcements_raw (
    id               BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol           VARCHAR(50)   DEFAULT NULL,
    announcement_dt  DATETIME      NOT NULL,
    trade_date       DATE          DEFAULT NULL,
    source           VARCHAR(100)  NOT NULL,
    category         VARCHAR(120)  DEFAULT NULL,
    headline         TEXT          NOT NULL,
    body             LONGTEXT,
    url              TEXT,
    attachment_url   TEXT,
    raw_payload_json LONGTEXT,
    content_hash     VARCHAR(64)   NOT NULL,
    fetched_at       DATETIME      DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_corporate_announcement_hash (content_hash),
    INDEX idx_corporate_announcement_symbol (symbol, announcement_dt),
    INDEX idx_corporate_announcement_date (trade_date, source),
    INDEX idx_corporate_announcement_category (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS corporate_actions (
    id             BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol         VARCHAR(50)  NOT NULL,
    ex_date        DATE         NOT NULL,
    action_type    VARCHAR(60)  NOT NULL,
    action_key     VARCHAR(191) NOT NULL,
    ratio_text     VARCHAR(80)  DEFAULT NULL,
    amount         DECIMAL(18,4) DEFAULT NULL,
    description    TEXT,
    source         VARCHAR(100) DEFAULT NULL,
    source_url     TEXT,
    created_at     DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_corporate_action (symbol, ex_date, action_type, action_key),
    INDEX idx_corporate_action_date (ex_date, action_type),
    INDEX idx_corporate_action_symbol (symbol, ex_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS data_quality_checks (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    check_dt        DATETIME     NOT NULL,
    trade_date      DATE         DEFAULT NULL,
    table_name      VARCHAR(100) NOT NULL,
    check_name      VARCHAR(120) NOT NULL,
    status          VARCHAR(30)  NOT NULL,
    severity        VARCHAR(30)  DEFAULT 'info',
    rows_checked    BIGINT       DEFAULT NULL,
    failed_count    BIGINT       DEFAULT NULL,
    summary         TEXT,
    details_json    LONGTEXT,
    created_at      DATETIME     DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_quality_date (trade_date, table_name, status),
    INDEX idx_quality_status (status, severity, check_dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
