-- News/event raw and linking tables.
-- These tables keep source news separate from display summaries and strategy outputs.

CREATE TABLE IF NOT EXISTS symbol_aliases (
    id           BIGINT AUTO_INCREMENT PRIMARY KEY,
    symbol       VARCHAR(50)  NOT NULL,
    alias_text   VARCHAR(220) NOT NULL,
    alias_type   VARCHAR(40)  NOT NULL,
    source       VARCHAR(100) DEFAULT NULL,
    is_active    TINYINT(1)   NOT NULL DEFAULT 1,
    created_at   DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_symbol_alias (symbol, alias_text, alias_type),
    INDEX idx_symbol_alias_symbol (symbol, is_active),
    INDEX idx_symbol_alias_text (alias_text)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS market_news_raw (
    id               BIGINT AUTO_INCREMENT PRIMARY KEY,
    source           VARCHAR(100) NOT NULL,
    source_tier      VARCHAR(10)  DEFAULT NULL,
    publisher        VARCHAR(160) DEFAULT NULL,
    headline         TEXT         NOT NULL,
    body             LONGTEXT,
    url              TEXT,
    published_at     DATETIME     DEFAULT NULL,
    fetched_at       DATETIME     DEFAULT CURRENT_TIMESTAMP,
    raw_payload_json LONGTEXT,
    content_hash     VARCHAR(64)  NOT NULL,
    language         VARCHAR(20)  DEFAULT NULL,
    country          VARCHAR(20)  DEFAULT NULL,
    created_at       DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_market_news_hash (content_hash),
    INDEX idx_market_news_source_date (source, published_at),
    INDEX idx_market_news_published (published_at),
    INDEX idx_market_news_fetched (fetched_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS event_symbol_links (
    id                 BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_source_table VARCHAR(80) NOT NULL,
    event_id           BIGINT      NOT NULL,
    symbol             VARCHAR(50) NOT NULL,
    company_name       VARCHAR(255) DEFAULT NULL,
    match_method       VARCHAR(60)  NOT NULL,
    confidence         DECIMAL(5,4) DEFAULT NULL,
    is_primary         TINYINT(1)   NOT NULL DEFAULT 1,
    created_at         DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_event_symbol_link (event_source_table, event_id, symbol, match_method),
    INDEX idx_event_symbol_link_symbol (symbol, created_at),
    INDEX idx_event_symbol_link_event (event_source_table, event_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS event_intelligence (
    id                    BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_source_table    VARCHAR(80) NOT NULL,
    event_id              BIGINT      NOT NULL,
    symbol                VARCHAR(50) DEFAULT NULL,
    event_type            VARCHAR(80) DEFAULT NULL,
    sentiment             VARCHAR(20) DEFAULT NULL,
    materiality_score     DECIMAL(6,3) DEFAULT NULL,
    confidence_score      DECIMAL(6,3) DEFAULT NULL,
    time_horizon          VARCHAR(40) DEFAULT NULL,
    risk_flags_json       LONGTEXT,
    affected_drivers_json LONGTEXT,
    summary_short         TEXT,
    summary_detailed      LONGTEXT,
    model_name            VARCHAR(100) DEFAULT NULL,
    model_version         VARCHAR(80)  DEFAULT NULL,
    processed_at          DATETIME     DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_event_intelligence_run (event_source_table, event_id, symbol, model_name, model_version),
    INDEX idx_event_intelligence_symbol (symbol, processed_at),
    INDEX idx_event_intelligence_type (event_type, sentiment)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
