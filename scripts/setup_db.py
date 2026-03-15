"""
setup_db.py
───────────
One-time script to create all tables on your Hostinger MySQL database:
  - nse_bhav_data   : daily bhavcopy rows (appended each trading day)
  - stock_master    : one row per stock with free float & company name

Run ONCE:
    python3 setup_db.py
"""

import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

DDL = """
CREATE TABLE IF NOT EXISTS nse_bhav_data (
    id              INT             NOT NULL AUTO_INCREMENT,
    symbol          VARCHAR(50)     NOT NULL,
    series          VARCHAR(10)     NOT NULL DEFAULT '',
    trade_date      DATE            NOT NULL,
    prev_close      DECIMAL(14, 4)  DEFAULT NULL,
    open_price      DECIMAL(14, 4)  DEFAULT NULL,
    high_price      DECIMAL(14, 4)  DEFAULT NULL,
    low_price       DECIMAL(14, 4)  DEFAULT NULL,
    last_price      DECIMAL(14, 4)  DEFAULT NULL,
    close_price     DECIMAL(14, 4)  DEFAULT NULL,
    avg_price       DECIMAL(14, 4)  DEFAULT NULL,
    ttl_trd_qty     BIGINT          DEFAULT NULL,
    turnover_lacs   DECIMAL(18, 4)  DEFAULT NULL,
    no_of_trades    BIGINT          DEFAULT NULL,
    deliv_qty       BIGINT          DEFAULT NULL,
    deliv_per       DECIMAL(8, 4)   DEFAULT NULL,
    inserted_at     DATETIME        DEFAULT CURRENT_TIMESTAMP
                                    ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_nse_bhav (symbol, series, trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

DDL_MASTER = """
CREATE TABLE IF NOT EXISTS stock_master (
    symbol          VARCHAR(50)     NOT NULL,
    company_name    VARCHAR(200)    DEFAULT NULL,
    free_float      DECIMAL(20, 2)  DEFAULT NULL,
    updated_at      DATETIME        DEFAULT CURRENT_TIMESTAMP
                                    ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (symbol)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

INDEX_TRADE_DATE = """
CREATE INDEX IF NOT EXISTS idx_nse_bhav_trade_date
    ON nse_bhav_data (trade_date DESC);
"""

INDEX_SYMBOL = """
CREATE INDEX IF NOT EXISTS idx_nse_bhav_symbol
    ON nse_bhav_data (symbol);
"""


def get_conn():
    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connection_timeout=30,
        charset="utf8mb4",
    )


def main():
    conn = get_conn()
    cursor = conn.cursor()
    try:
        # ── Daily bhavcopy table ──────────────────────────────────────────────
        cursor.execute(DDL)
        conn.commit()
        print("✅  Table 'nse_bhav_data' is ready.")

        # ── Stock master table ────────────────────────────────────────────────
        cursor.execute(DDL_MASTER)
        conn.commit()
        print("✅  Table 'stock_master' is ready.")

        # ── Indexes (wrapped in try/except for older MySQL compatibility) ─────
        for idx_sql in (INDEX_TRADE_DATE, INDEX_SYMBOL):
            try:
                cursor.execute(idx_sql)
                conn.commit()
            except mysql.connector.Error:
                pass  # Index may already exist

        print("✅  Indexes are ready.")
        print("")
        print("Next step: run extract_master.py locally, then upload")
        print("master_data.sql and run it via phpMyAdmin to seed stock_master.")
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
