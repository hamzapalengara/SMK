"""
migrate_signals.py
──────────────────
One-time migration: creates the stock_signals table.
Run ONCE on the server after uploading:

    python3 migrate_signals.py
"""

import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

DDL = """
CREATE TABLE IF NOT EXISTS stock_signals (
    id             INT             NOT NULL AUTO_INCREMENT,
    symbol         VARCHAR(50)     NOT NULL,
    trade_date     DATE            NOT NULL,
    avg_del_5      DECIMAL(20, 4)  DEFAULT NULL,
    avg_del_30     DECIMAL(20, 4)  DEFAULT NULL,
    avg_vol_5      DECIMAL(20, 4)  DEFAULT NULL,
    avg_vol_30     DECIMAL(20, 4)  DEFAULT NULL,
    del_ratio      DECIMAL(10, 4)  DEFAULT NULL,
    vol_ratio      DECIMAL(10, 4)  DEFAULT NULL,
    signal_active  TINYINT(1)      NOT NULL DEFAULT 0,
    days_available INT             DEFAULT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_stock_signal (symbol, trade_date),
    INDEX idx_signal_date (trade_date DESC),
    INDEX idx_signal_active (signal_active, trade_date DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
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
        cursor.execute(DDL)
        conn.commit()
        print("✅  Table 'stock_signals' is ready.")
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    main()
