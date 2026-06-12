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
            e.feature_dt,
            e.event_dt,
            e.event_type,
            e.sentiment,
            e.direction,
            e.confirmation_status,
            e.event_signal_score,
            e.materiality_score,
            e.source_trust_score,
            e.freshness_score,
            e.intraday_confirmation_score,
            e.delivery_confirmation_score,
            e.price_reaction_30m,
            e.volume_ratio_30m,
            e.relative_strength_30m,
            e.source_name,
            e.source_tier,
            COALESCE(ei.summary_short, e.headline) AS headline,
            ei.summary_detailed,
            e.source_url,
            ROUND(((COALESCE(ltp.ltp, b.close_price) - b.prev_close) / b.prev_close) * 100, 2) AS daily_pct_change
        FROM event_signal_features e
        LEFT JOIN event_intelligence ei ON e.event_id = ei.event_id AND e.event_source_table = ei.event_source_table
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
        WHERE e.feature_dt >= DATE_SUB(NOW(), INTERVAL 7 DAY)
        ORDER BY e.feature_dt DESC, e.event_signal_score DESC, e.symbol ASC
        LIMIT 10
        """
        cursor.execute(sql)
        print("Success! Rows:", len(cursor.fetchall()))
except Exception as e:
    print("Error:", str(e))
