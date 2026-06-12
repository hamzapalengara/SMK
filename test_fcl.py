import os
import pymysql
from dotenv import load_dotenv

load_dotenv()

try:
    conn = pymysql.connect(
        host=os.getenv('DB_HOST', 'srv1127.hstgr.io'),
        port=int(os.getenv('DB_PORT', 3306)),
        user=os.getenv('DB_USER', 'u159571437_smkdata'),
        password=os.getenv('DB_PASSWORD', 'Smkdata@123'),
        database=os.getenv('DB_NAME', 'u159571437_smkdata'),
        cursorclass=pymysql.cursors.DictCursor
    )
    with conn.cursor() as cursor:
        sql = """
        SELECT
            e.symbol,
            b.trade_date,
            b.prev_close,
            b.close_price,
            ltp.ltp,
            e.price_reaction_30m,
            ROUND(
                CASE 
                    WHEN ltp.ltp IS NOT NULL AND b.trade_date < CURDATE() THEN ((ltp.ltp - b.close_price) / b.close_price) * 100
                    ELSE ((b.close_price - b.prev_close) / b.prev_close) * 100
                END
            , 2) AS daily_pct_change
        FROM event_signal_features e
        LEFT JOIN nse_bhav_data b ON e.symbol = b.symbol 
            AND b.series = 'EQ' 
            AND b.trade_date = (SELECT MAX(trade_date) FROM nse_bhav_data WHERE series = 'EQ')
        LEFT JOIN (
            SELECT o.symbol, o.close AS ltp
            FROM intraday_ohlcv o
            INNER JOIN (
                SELECT symbol, MAX(dt) AS max_dt
                FROM intraday_ohlcv
                WHERE DATE(dt) = CURDATE() AND tf = '5m'
                GROUP BY symbol
            ) latest ON o.symbol = latest.symbol AND o.dt = latest.max_dt AND o.tf = '5m'
        ) ltp ON e.symbol = ltp.symbol
        WHERE e.symbol = 'FCL'
        ORDER BY e.feature_dt DESC
        LIMIT 1
        """
        cursor.execute(sql)
        row = cursor.fetchone()
        print("FCL Data:", row)
except Exception as e:
    print("Error:", str(e))
