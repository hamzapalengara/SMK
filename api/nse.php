<?php
/**
 * NSE Analysis API
 * ────────────────
 * Place this file at:
 *   public_html/api/nse.php
 *
 * Endpoints (query ?type=...):
 *   ?type=result     30-day rolling bhavcopy + free float calculations (signal-active stocks)
 *   ?type=analysis   30-day rolling volume & rotation % per stock (signal-active stocks)
 *   ?type=delivery   Delivery % ranked, 30-day rolling (signal-active stocks)
 *   ?type=signals    Latest signal status for all quality-filtered stocks (diagnostic)
 *   ?type=dates      List of available trade dates in DB
 *
 * Optional params:
 *   &date=2026-02-27   Use a specific date instead of latest
 *   &series=EQ         Filter by series (default: EQ)
 *   &format=json       Return JSON instead of CSV (default: csv)
 *
 * Excel Power Query URL examples:
 *   https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=result
 *   https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=analysis
 *   https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=delivery
 */

// ── Security: simple API key check (optional, recommended) ───────────────────
// Uncomment and set a key to restrict access:
// define('API_KEY', 'your-secret-key-here');
// if (!isset($_GET['key']) || $_GET['key'] !== API_KEY) {
//     http_response_code(401); die('Unauthorized');
// }

// ── DB config (outside public_html) ──────────────────────────────────────────
require_once '/home/u159571437/nse_pipeline/db_config.php';

// ── CORS: allow Excel / external clients ─────────────────────────────────────
header('Access-Control-Allow-Origin: *');

// ── Parse params ─────────────────────────────────────────────────────────────
$type   = $_GET['type']   ?? 'result';
$series = $_GET['series'] ?? 'EQ';
$format = $_GET['format'] ?? 'csv';
$date   = $_GET['date']   ?? null;   // YYYY-MM-DD or null for latest
$class  = $_GET['class']  ?? null;   // e.g. FRESH_BUY or FRESH_BUY,ACTIVE_BUY

// Sanitise
$type   = preg_replace('/[^a-z_]/', '', strtolower($type));
$series = preg_replace('/[^A-Z0-9]/', '', strtoupper($series));
$format = $format === 'json' ? 'json' : 'csv';
if ($date && !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date))
    $date = null;

// Valid signal classes — whitelist to prevent injection
$valid_classes = ['FRESH_BUY','ACTIVE_BUY','STALE_BUY',
                  'FRESH_DISTRIBUTE','ACTIVE_DISTRIBUTE','STALE_DISTRIBUTE',
                  'WATCH','FADING','NONE'];
$class_filter      = null;   // SQL fragment
$class_params      = [];     // PDO params for class filter
if ($class) {
    $requested = array_filter(array_map('trim', explode(',', strtoupper($class))));
    $allowed   = array_intersect($requested, $valid_classes);
    if (!empty($allowed)) {
        $placeholders = [];
        foreach (array_values($allowed) as $i => $c) {
            $key = ':cls' . $i;
            $placeholders[]  = $key;
            $class_params[$key] = $c;
        }
        $class_filter = 'AND s.signal_class IN (' . implode(',', $placeholders) . ')';
    }
}

// ── Connect ───────────────────────────────────────────────────────────────────
try {
    $pdo = get_pdo();
} catch (PDOException $e) {
    http_response_code(503);
    die(json_encode(['error' => 'DB connection failed: ' . $e->getMessage()]));
}

// ── Resolve trade date ────────────────────────────────────────────────────────
if ($date) {
    $trade_date = $date;
} else {
    $row = $pdo->query(
        "SELECT MAX(trade_date) AS d FROM nse_bhav_data WHERE series = " .
        $pdo->quote($series)
    )->fetch();
    $trade_date = $row['d'] ?? null;
}

if (!$trade_date) {
    http_response_code(404);
    die(json_encode(['error' => 'No data found in database.']));
}

// ── Queries ───────────────────────────────────────────────────────────────────

$queries = [

    // ── RESULT: 30-day rolling bhavcopy (signal-active stocks) ──────────────────
    'result' => [
        'sql' => "
            SELECT
                b.symbol,
                b.series,
                b.trade_date,
                b.prev_close,
                b.open_price,
                b.high_price,
                b.low_price,
                b.last_price,
                b.close_price,
                b.avg_price,
                b.ttl_trd_qty,
                b.turnover_lacs,
                b.no_of_trades,
                b.deliv_qty,
                b.deliv_per
            FROM nse_bhav_data b
            INNER JOIN (
                SELECT symbol
                FROM stock_signals
                WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
                  AND signal_active = 1
                  AND symbol NOT LIKE '%ETF%'
                  AND symbol NOT LIKE '%BEES%'
                  AND symbol NOT LIKE 'SETF%'
            ) sig ON b.symbol = sig.symbol
            INNER JOIN (
                SELECT DISTINCT trade_date
                FROM nse_bhav_data
                WHERE series = :series2
                ORDER BY trade_date DESC
                LIMIT 30
            ) d30 ON b.trade_date = d30.trade_date
            WHERE b.series = :series
            ORDER BY b.trade_date DESC, b.symbol ASC
        ",
        'params' => [':series' => $series, ':series2' => $series],
    ],

    // ── ANALYSIS: 30-day rolling volume (absolute) — signal-active stocks ───────
    // Uses last-30-dates subquery join — no window functions, works on MySQL 5.7+
    'analysis' => [
        'sql' => "
            SELECT
                b.symbol,
                COUNT(DISTINCT b.trade_date)                               AS days_of_data,
                MAX(b.trade_date)                                          AS latest_date,
                SUM(b.ttl_trd_qty)                                         AS total_30d_vol,
                SUM(b.deliv_qty)                                           AS total_30d_deliv,
                MAX(CASE WHEN b.trade_date = d30.date1 THEN b.ttl_trd_qty END) AS d0_vol,
                MAX(CASE WHEN b.trade_date = d30.date2 THEN b.ttl_trd_qty END) AS d1_vol
            FROM nse_bhav_data b
            INNER JOIN (
                SELECT symbol
                FROM stock_signals
                WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
                  AND symbol NOT LIKE '%ETF%'
                  AND symbol NOT LIKE '%BEES%'
                  AND symbol NOT LIKE 'SETF%'
            ) sig ON b.symbol = sig.symbol
            INNER JOIN (
                SELECT
                    SUBSTRING_INDEX(SUBSTRING_INDEX(GROUP_CONCAT(trade_date ORDER BY trade_date DESC), ',', 1), ',', -1) AS date1,
                    CASE WHEN COUNT(*) >= 2 THEN SUBSTRING_INDEX(SUBSTRING_INDEX(GROUP_CONCAT(trade_date ORDER BY trade_date DESC), ',', 2), ',', -1) END AS date2,
                    MIN(trade_date) AS min_date
                FROM (
                    SELECT DISTINCT trade_date
                    FROM nse_bhav_data
                    WHERE series = :series2
                    ORDER BY trade_date DESC
                    LIMIT 30
                ) d
            ) d30 ON b.trade_date >= d30.min_date
            WHERE b.series = :series
            GROUP BY b.symbol
            ORDER BY total_30d_vol DESC
        ",
        'params' => [':series' => $series, ':series2' => $series],
    ],

    // ── DELIVERY: delivery % ranked, 30-day rolling (signal-active stocks) ──────
    'delivery' => [
        'sql' => "
            SELECT
                b.symbol,
                b.trade_date,
                b.close_price,
                b.ttl_trd_qty,
                b.deliv_qty,
                b.deliv_per
            FROM nse_bhav_data b
            INNER JOIN (
                SELECT symbol
                FROM stock_signals
                WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
                  AND signal_active = 1
                  AND symbol NOT LIKE '%ETF%'
                  AND symbol NOT LIKE '%BEES%'
                  AND symbol NOT LIKE 'SETF%'
            ) sig ON b.symbol = sig.symbol
            INNER JOIN (
                SELECT DISTINCT trade_date
                FROM nse_bhav_data
                WHERE series = :series2
                ORDER BY trade_date DESC
                LIMIT 30
            ) d30 ON b.trade_date = d30.trade_date
            WHERE b.series = :series
            ORDER BY b.trade_date DESC, b.deliv_per DESC
        ",
        'params' => [':series' => $series, ':series2' => $series],
    ],

    // ── DATES: available trade dates ─────────────────────────────────────────
    'dates' => [
        'sql' => "
            SELECT DISTINCT trade_date, COUNT(*) AS symbols
            FROM nse_bhav_data
            WHERE series = :series
            GROUP BY trade_date
            ORDER BY trade_date DESC
            LIMIT 30
        ",
        'params' => [':series' => $series],
    ],

    // ── MASTER: read stock_master for editing in Google Sheets ────────────────
    'master' => [
        'sql' => "
            SELECT symbol, company_name, free_float, updated_at
            FROM stock_master
            ORDER BY symbol
        ",
        'params' => [],
    ],

    // ── INTRADAY: today's intraday breakdown signals ────────────────────────────
    'intraday' => [
        'sql' => "
            SELECT
                i.symbol, i.signal_dt, i.signal_type,
                i.close_price, i.open_price,
                ROUND(i.pct_from_open, 2)        AS pct_from_open,
                i.opening_range_low,
                i.sector,
                COALESCE(m.index_label, '')      AS index_label,
                ROUND(i.sector_pct_from_open, 2) AS sector_pct_from_open,
                ROUND(i.adv_dec_ratio, 2)        AS adv_dec_ratio,
                i.volume, i.avg_volume_20,
                ROUND(i.volume_ratio, 2)         AS volume_ratio,
                i.prev_day_low,
                ROUND(i.dist_to_support, 2)      AS dist_to_support,
                i.entry_price,
                i.stop_loss,
                i.target_price
            FROM intraday_signals i
            LEFT JOIN (
                SELECT symbol, MIN(index_label) AS index_label
                FROM nse_index_map
                GROUP BY symbol
            ) m ON i.symbol = m.symbol
            WHERE DATE(i.signal_dt) = CURDATE()
            ORDER BY i.signal_dt DESC
        ",
        'params'      => [],
        'allow_empty' => true,
    ],

    // ── SWING INTRADAY: today's institutional-breakout signals at 09:30 ─────────
    'swing_intraday' => [
        'sql' => "
            SELECT
                si.symbol,
                COALESCE(sec.sector, si.sector, '')   AS sector,
                COALESCE(idx.index_label, si.index_label, '') AS index_label,
                si.signal_dt,
                ROUND(si.open_price, 2)               AS open_price,
                ROUND(si.close_price, 2)              AS close_price,
                si.prev_date,
                ROUND(si.prev_open, 2)                AS prev_open,
                ROUND(si.prev_close, 2)               AS prev_close,
                ROUND(si.prev_high, 2)                AS prev_high,
                ROUND(si.prev_low, 2)                 AS prev_low,
                si.vol_last10min,
                ROUND(si.avg_vol_20bars, 0)           AS avg_vol_20bars,
                ROUND(si.vol_ratio_eod, 2)            AS vol_ratio_eod,
                ROUND(si.del_ratio, 2)                AS del_ratio,
                COALESCE(si.signal_type, 'breakout')  AS signal_type,
                ROUND(si.entry_price, 2)              AS entry_price,
                ROUND(si.stop_loss, 2)                AS stop_loss,
                ROUND(si.target_price, 2)             AS target_price,
                ROUND(si.risk_reward, 2)              AS risk_reward,
                ROUND(COALESCE(si.pct_from_key_level, si.pct_above_prev_high), 2) AS pct_from_key_level
            FROM swing_intraday_signals si
            LEFT JOIN (
                SELECT symbol, MAX(sector) AS sector
                FROM nse_index_map
                WHERE sector IS NOT NULL AND sector != ''
                GROUP BY symbol
            ) sec ON si.symbol COLLATE utf8mb4_unicode_ci = sec.symbol
            LEFT JOIN (
                SELECT symbol, MIN(index_label) AS index_label
                FROM nse_index_map
                GROUP BY symbol
            ) idx ON si.symbol COLLATE utf8mb4_unicode_ci = idx.symbol
            WHERE DATE(si.signal_dt) = CURDATE()
            ORDER BY si.pct_above_prev_high ASC
        ",
        'params'      => [],
        'allow_empty' => true,
    ],

    // ── SIGNALS: latest signal status for all tracked stocks ──────────────────
    'signals' => [
        'sql' => "
            SELECT
                s.symbol,
                s.trade_date,
                s.signal_class,
                s.signal_direction,
                s.signal_age,
                ROUND(s.close_position, 2)  AS close_position,
                ROUND(s.del_ratio,  4)      AS del_ratio,
                ROUND(s.vol_ratio,  4)      AS vol_ratio,
                s.del_days_above_5,
                s.vol_days_above_5,
                s.signal_active,
                s.days_available,
                ROUND(s.avg_del_5,  2)      AS avg_del_5,
                ROUND(s.avg_del_30, 2)      AS avg_del_30,
                ROUND(s.avg_vol_5,  2)      AS avg_vol_5,
                ROUND(s.avg_vol_30, 2)      AS avg_vol_30,
                COALESCE(m.index_label, '')          AS index_label,
                COALESCE(m.sector, '')               AS sector,
                COALESCE(b.close_price, 0)           AS close_price,
                COALESCE(ltp.ltp, b.close_price, 0)  AS ltp,
                s.entry_price,
                s.stop_loss,
                s.target_price
            FROM stock_signals s
            LEFT JOIN nse_index_map m ON s.symbol = m.symbol
            LEFT JOIN nse_bhav_data b ON s.symbol = b.symbol
                AND b.trade_date = s.trade_date
                AND b.series = 'EQ'
            LEFT JOIN (
                SELECT o.symbol, o.close AS ltp
                FROM intraday_ohlcv o
                INNER JOIN (
                    SELECT symbol, MAX(dt) AS max_dt
                    FROM intraday_ohlcv
                    WHERE DATE(dt) = CURDATE() AND tf = '5m'
                    GROUP BY symbol
                ) latest ON o.symbol = latest.symbol AND o.dt = latest.max_dt AND o.tf = '5m'
            ) ltp ON s.symbol = ltp.symbol
            WHERE s.trade_date = (SELECT MAX(trade_date) FROM stock_signals)
              AND s.symbol NOT LIKE '%%ETF%%'
              AND s.symbol NOT LIKE '%%BEES%%'
              AND s.symbol NOT LIKE 'SETF%%'
              {$class_filter}
            ORDER BY
                FIELD(s.signal_class,
                    'FRESH_BUY','ACTIVE_BUY','STALE_BUY',
                    'FRESH_DISTRIBUTE','ACTIVE_DISTRIBUTE','STALE_DISTRIBUTE',
                    'WATCH','FADING','NONE'),
                s.del_ratio DESC
        ",
        'params' => $class_params,
    ],

    // ── SCANNER INTRADAY: all stocks with today's computed metrics ───────────────
    'scanner_intraday' => [
        'sql' => "
            SELECT
                base.symbol,
                COALESCE(sec.sector, '')                                                AS sector,
                COALESCE(idx.index_label, '')                                           AS index_label,
                ROUND(prev.close_price, 2)                                              AS prev_close,
                ROUND(base.open_price, 2)                                               AS open_price,
                ROUND(base.orl, 2)                                                      AS orl,
                ROUND(base.orh, 2)                                                      AS orh,
                ROUND(base.close_price, 2)                                              AS close_price,
                ROUND(vwap_calc.vwap, 2)                                                AS vwap,
                ROUND(base.ltp, 2)                                                      AS ltp,
                ROUND((base.open_price - prev.close_price) / prev.close_price * 100, 2) AS gap_pct,
                ROUND((base.close_price - base.open_price) / base.open_price * 100, 2)  AS pct_from_open,
                base.volume,
                ROUND(avgvol.avg_vol, 0)                                                AS avg_volume,
                ROUND(base.volume / NULLIF(avgvol.avg_vol, 0), 2)                      AS volume_ratio,
                CASE WHEN base.close_price < base.orl THEN 1 ELSE 0 END                AS bd_c1,
                CASE WHEN base.close_price > base.orh THEN 1 ELSE 0 END                AS bo_c1,
                COALESCE(sig.signal_type, '')                                           AS signal_fired
            FROM (
                SELECT
                    o.symbol,
                    MAX(CASE WHEN TIME(o.dt) = '09:20:00' THEN o.open  END)                          AS open_price,
                    MAX(CASE WHEN TIME(o.dt) = '09:30:00' THEN o.close END)                          AS close_price,
                    MAX(CASE WHEN o.dt = lt.max_dt       THEN o.close END)                           AS ltp,
                    MIN(CASE WHEN TIME(o.dt) IN ('09:20:00','09:25:00') THEN o.low  END)             AS orl,
                    MAX(CASE WHEN TIME(o.dt) IN ('09:20:00','09:25:00') THEN o.high END)             AS orh,
                    MAX(CASE WHEN TIME(o.dt) = '09:30:00' THEN o.volume END)                         AS volume
                FROM intraday_ohlcv o
                LEFT JOIN (
                    SELECT symbol, MAX(dt) AS max_dt
                    FROM intraday_ohlcv
                    WHERE DATE(dt) = CURDATE() AND tf = '5m'
                    GROUP BY symbol
                ) lt ON o.symbol = lt.symbol
                WHERE DATE(o.dt) = CURDATE() AND o.tf = '5m'
                GROUP BY o.symbol
                HAVING close_price IS NOT NULL AND open_price IS NOT NULL
            ) base
            LEFT JOIN nse_bhav_data prev ON base.symbol = prev.symbol
                AND prev.series = 'EQ'
                AND prev.trade_date = (
                    SELECT MAX(trade_date) FROM nse_bhav_data
                    WHERE series = 'EQ' AND trade_date < CURDATE()
                )
            LEFT JOIN (
                SELECT symbol, ROUND(AVG(volume)) AS avg_vol
                FROM (
                    SELECT symbol, volume,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY dt DESC) AS rn
                    FROM intraday_ohlcv
                    WHERE tf = '5m' AND DATE(dt) < CURDATE() AND volume > 0
                ) ranked
                WHERE rn <= 20
                GROUP BY symbol
            ) avgvol ON base.symbol = avgvol.symbol
            LEFT JOIN (
                SELECT symbol, MAX(sector) AS sector
                FROM nse_index_map
                WHERE sector IS NOT NULL AND sector != ''
                GROUP BY symbol
            ) sec ON base.symbol = sec.symbol
            LEFT JOIN (
                SELECT symbol, MIN(index_label) AS index_label
                FROM nse_index_map
                GROUP BY symbol
            ) idx ON base.symbol = idx.symbol
            LEFT JOIN (
                SELECT symbol, signal_type
                FROM intraday_signals
                WHERE DATE(signal_dt) = CURDATE()
            ) sig ON base.symbol = sig.symbol
            LEFT JOIN (
                SELECT symbol,
                       SUM((high + low + close) / 3 * volume) / NULLIF(SUM(volume), 0) AS vwap
                FROM intraday_ohlcv
                WHERE DATE(dt) = CURDATE() AND tf = '5m' AND TIME(dt) <= '09:30:00'
                GROUP BY symbol
            ) vwap_calc ON base.symbol = vwap_calc.symbol
            ORDER BY ABS(ROUND((base.close_price - base.open_price) / base.open_price * 100, 2)) DESC
        ",
        'params' => [],
        'allow_empty' => true,
    ],

    // ── SCANNER SWING: all stocks with swing metrics, no signal filter ────────────
    'scanner_swing' => [
        'sql' => "
            SELECT
                s.symbol,
                COALESCE(sec.sector, '')        AS sector,
                COALESCE(idx.index_label, '')   AS index_label,
                s.trade_date,
                COALESCE(s.signal_class, 'NONE') AS signal_class,
                COALESCE(s.signal_direction, '') AS signal_direction,
                s.signal_active,
                s.signal_age,
                ROUND(s.del_ratio,  2)           AS del_ratio,
                ROUND(s.vol_ratio,  2)           AS vol_ratio,
                s.del_days_above_5,
                s.vol_days_above_5,
                ROUND(s.close_position, 2)       AS close_position,
                ROUND(s.avg_del_5,  0)           AS avg_del_5,
                ROUND(s.avg_del_30, 0)           AS avg_del_30,
                ROUND(s.avg_vol_5,  0)           AS avg_vol_5,
                ROUND(s.avg_vol_30, 0)           AS avg_vol_30,
                ROUND(s.del_pct_ratio, 2)        AS del_pct_ratio,
                ROUND(s.pct_change_5d, 2)        AS pct_change_5d,
                ROUND(s.atr_ratio, 2)            AS atr_ratio,
                ROUND(s.sma_20_slope_pct, 2)     AS sma_20_slope_pct,
                ROUND(s.float_del_pct, 4)        AS float_del_pct,
                sm.free_float,
                COALESCE(b.close_price, 0)       AS ltp
            FROM stock_signals s
            LEFT JOIN (
                SELECT symbol, MAX(sector) AS sector
                FROM nse_index_map
                WHERE sector IS NOT NULL AND sector != ''
                GROUP BY symbol
            ) sec ON s.symbol = sec.symbol
            LEFT JOIN (
                SELECT symbol, MIN(index_label) AS index_label
                FROM nse_index_map
                GROUP BY symbol
            ) idx ON s.symbol = idx.symbol
            LEFT JOIN nse_bhav_data b ON s.symbol = b.symbol
                AND b.series = 'EQ'
                AND b.trade_date = :tdate
            LEFT JOIN stock_master sm ON s.symbol = sm.symbol
            WHERE s.trade_date = :tdate2
              AND s.symbol NOT LIKE '%%ETF%%'
              AND s.symbol NOT LIKE '%%BEES%%'
              AND s.symbol NOT LIKE 'SETF%%'
            ORDER BY s.del_ratio DESC
        ",
        'params' => [':tdate' => $trade_date, ':tdate2' => $trade_date],
        'allow_empty' => true,
    ],

    // ── VALIDATESWING: base data + conditions for client validation ────────────
    'validateswing' => [
        'sql' => "
            SELECT
                s.symbol,
                s.trade_date,
                COALESCE(m.index_label, '')      AS index_label,
                COALESCE(m.sector, '')           AS sector,
                s.signal_class,
                s.signal_active,
                s.signal_direction,
                s.signal_age,
                ROUND(s.del_ratio,  4)           AS del_ratio,
                ROUND(s.vol_ratio,  4)           AS vol_ratio,
                s.del_days_above_5,
                s.vol_days_above_5,
                ROUND(s.avg_del_5,  2)           AS avg_del_5,
                ROUND(s.avg_del_30, 2)           AS avg_del_30,
                ROUND(s.avg_vol_5,  2)           AS avg_vol_5,
                ROUND(s.avg_vol_30, 2)           AS avg_vol_30,
                ROUND(s.close_position, 4)       AS close_position,
                COALESCE(b.close_price, 0)       AS close_price,
                IF(s.del_ratio >= 2.0,           1, 0) AS c1_del_pass,
                IF(s.vol_ratio >= 1.5,           1, 0) AS c2_vol_pass,
                IF(s.del_days_above_5 >= 3,      1, 0) AS c3_del_days_pass,
                IF(s.vol_days_above_5 >= 3,      1, 0) AS c4_vol_days_pass,
                s.entry_price,
                s.stop_loss,
                s.target_price
            FROM stock_signals s
            LEFT JOIN nse_index_map m ON s.symbol = m.symbol
            LEFT JOIN nse_bhav_data b ON s.symbol = b.symbol
                AND b.trade_date = s.trade_date
                AND b.series = 'EQ'
            WHERE s.trade_date = (SELECT MAX(trade_date) FROM stock_signals)
              AND s.symbol NOT LIKE '%%ETF%%'
              AND s.symbol NOT LIKE '%%BEES%%'
              AND s.symbol NOT LIKE 'SETF%%'
            ORDER BY s.signal_active DESC, s.del_ratio DESC
        ",
        'params' => [],
    ],

    // ── VALIDATEINTRADAY: today's signals with all 6 condition pass/fail ─────────
    'validateintraday' => [
        'sql' => "
            SELECT
                i.symbol,
                i.signal_dt,
                i.signal_type,
                COALESCE(m.index_label, '')      AS index_label,
                i.sector,
                i.close_price,
                COALESCE(ltp.ltp, i.close_price) AS ltp,
                i.open_price,
                i.opening_range_low,
                i.opening_range_high,
                ROUND(i.pct_from_open, 2)        AS pct_from_open,
                ROUND(i.sector_pct_from_open, 2) AS sector_pct_from_open,
                ROUND(i.sector_orl_pct, 2)       AS sector_orl_pct,
                ROUND(i.sector_orh_pct, 2)       AS sector_orh_pct,
                ROUND(i.adv_dec_ratio, 2)        AS adv_dec_ratio,
                ROUND(i.volume_ratio, 2)         AS volume_ratio,
                i.volume,
                i.avg_volume_20,
                ROUND(i.dist_to_support, 2)      AS dist_to_support,
                ROUND(i.dist_to_resistance, 2)   AS dist_to_resistance,
                i.entry_price,
                i.stop_loss,
                i.target_price,
                i.vwap,
                ROUND(i.gap_pct, 2)              AS gap_pct,
                IF(i.signal_type = 'breakdown',
                   IF(i.close_price < i.opening_range_low, 1, 0),
                   IF(i.close_price > i.opening_range_high, 1, 0))              AS c1_orl_pass,
                1 AS c2_sector_pass,
                IF(i.signal_type = 'breakdown',
                   IF(i.sector_pct_from_open IS NOT NULL AND i.pct_from_open < i.sector_pct_from_open, 1, 0),
                   IF(i.sector_pct_from_open IS NOT NULL AND i.pct_from_open > i.sector_pct_from_open, 1, 0)) AS c3_relative_pass,
                IF(i.signal_type = 'breakdown',
                   IF(i.adv_dec_ratio < 1.2, 1, 0),
                   IF(i.adv_dec_ratio > 1.2, 1, 0))                             AS c4_adv_dec_pass,
                IF(i.volume_ratio > 1.5, 1, 0)                                  AS c5_vol_pass,
                IF(i.signal_type = 'breakdown',
                   IF(i.pct_from_open > -6, 1, 0),
                   IF(i.pct_from_open < 6,  1, 0))                              AS c6_momentum_pass,
                IF(i.signal_type = 'breakdown',
                   IF(i.vwap IS NOT NULL AND i.close_price < i.vwap, 1, 0),
                   IF(i.vwap IS NOT NULL AND i.close_price > i.vwap AND ((i.close_price - i.vwap)/i.vwap*100) < 1, 1, 0)) AS c7_vwap_pass
            FROM intraday_signals i
            LEFT JOIN (
                SELECT symbol, MIN(index_label) AS index_label
                FROM nse_index_map
                GROUP BY symbol
            ) m ON i.symbol = m.symbol
            LEFT JOIN (
                SELECT o.symbol, o.close AS ltp
                FROM intraday_ohlcv o
                INNER JOIN (
                    SELECT symbol, MAX(dt) AS max_dt
                    FROM intraday_ohlcv
                    WHERE DATE(dt) = CURDATE() AND tf = '5m'
                    GROUP BY symbol
                ) latest ON o.symbol = latest.symbol AND o.dt = latest.max_dt AND o.tf = '5m'
            ) ltp ON i.symbol = ltp.symbol
            WHERE DATE(i.signal_dt) = CURDATE()
            ORDER BY i.signal_dt DESC
        ",
        'params'      => [],
        'allow_empty' => true,
    ],

];

// ── Diagnostics Intercept ───────────────────────────────────────────────────
if ($type === 'diagnostics') {
    $path = '/home/u159571437/nse_pipeline/intraday_diagnostics.json';
    if (!file_exists($path)) { $path = '/home/u159571437/nse_pipeline/derived/intraday/intraday_diagnostics.json'; }
    if (!file_exists($path)) { $path = __DIR__ . '/../intraday_diagnostics.json'; }
    if (!file_exists($path)) { $path = __DIR__ . '/../../intraday_diagnostics.json'; }
    if (!file_exists($path)) { $path = __DIR__ . '/../../derived/intraday/intraday_diagnostics.json'; }
    
    if (!file_exists($path)) {
        header('Content-Type: application/json');
        echo json_encode(['error' => 'Diagnostics not generated yet']);
        exit;
    }
    header('Content-Type: application/json');
    echo file_get_contents($path);
    exit;
}

if ($type === 'swing_diagnostics') {
    $path = '/home/u159571437/nse_pipeline/swing_diagnostics.json';
    if (!file_exists($path)) { $path = '/home/u159571437/nse_pipeline/derived/swing/swing_diagnostics.json'; }
    if (!file_exists($path)) { $path = __DIR__ . '/../swing_diagnostics.json'; }
    if (!file_exists($path)) { $path = __DIR__ . '/../../swing_diagnostics.json'; }
    if (!file_exists($path)) { $path = __DIR__ . '/../../derived/swing/swing_diagnostics.json'; }

    if (!file_exists($path)) {
        header('Content-Type: application/json');
        echo json_encode(['error' => 'Swing diagnostics not generated yet']);
        exit;
    }
    header('Content-Type: application/json');
    echo file_get_contents($path);
    exit;
}

// ── News intercept ────────────────────────────────────────────────────────────
if ($type === 'news') {
    header('Content-Type: application/json; charset=utf-8');
    // Check table exists
    $tableCheck = $pdo->query("SHOW TABLES LIKE 'stock_news'")->fetch();
    if (!$tableCheck) {
        echo json_encode(['meta' => ['type' => 'news', 'rows' => 0, 'generated' => date('Y-m-d H:i:s')], 'data' => []]);
        exit;
    }
    $sym = isset($_GET['symbol']) ? preg_replace('/[^A-Z0-9&]/', '', strtoupper($_GET['symbol'])) : null;
    $sentFilter = isset($_GET['sentiment']) ? preg_replace('/[^a-z]/', '', strtolower($_GET['sentiment'])) : null;
    $validSentiments = ['positive', 'negative', 'neutral'];
    $where = ['n.published_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)'];
    $params = [];
    if ($sym) {
        $where[] = '(n.symbol = :symbol OR n.symbol IS NULL)';
        $params[':symbol'] = $sym;
    }
    if ($sentFilter && in_array($sentFilter, $validSentiments)) {
        $where[] = 'n.sentiment = :sentiment';
        $params[':sentiment'] = $sentFilter;
    }
    $whereSQL = implode(' AND ', $where);
    $stmt = $pdo->prepare("
        SELECT MIN(n.id) AS id, n.symbol, n.sentiment,
               SUBSTRING(n.summary, 1, 200) AS summary,
               MAX(n.published_at) AS published_at
        FROM stock_news n
        WHERE {$whereSQL}
        GROUP BY n.symbol, n.sentiment, LEFT(n.summary, 80)
        ORDER BY published_at DESC
        LIMIT 50
    ");
    $stmt->execute($params);
    $rows = $stmt->fetchAll();
    echo json_encode([
        'meta' => ['type' => 'news', 'rows' => count($rows), 'generated' => date('Y-m-d H:i:s')],
        'data' => $rows,
    ]);
    exit;
}

// Event radar intercept: derived event confirmation features.
if ($type === 'event_radar') {
    header('Content-Type: application/json; charset=utf-8');
    $tableCheck = $pdo->query("SHOW TABLES LIKE 'event_signal_features'")->fetch();
    if (!$tableCheck) {
        echo json_encode(['meta' => ['type' => 'event_radar', 'rows' => 0, 'generated' => date('Y-m-d H:i:s')], 'data' => []]);
        exit;
    }

    $sym = isset($_GET['symbol']) ? preg_replace('/[^A-Z0-9&]/', '', strtoupper($_GET['symbol'])) : null;
    $status = isset($_GET['status']) ? preg_replace('/[^a-z_]/', '', strtolower($_GET['status'])) : null;
    $limit = isset($_GET['limit']) ? (int)$_GET['limit'] : 100;
    if ($limit < 1) { $limit = 100; }
    if ($limit > 250) { $limit = 250; }

    $validStatuses = ['confirmed', 'watch', 'risk_alert', 'awaiting_confirmation', 'event_failure', 'context', 'ignore'];
    $where = ['e.feature_dt >= DATE_SUB(NOW(), INTERVAL 7 DAY)'];
    $params = [':limit' => $limit];
    if ($sym) {
        $where[] = 'e.symbol = :symbol';
        $params[':symbol'] = $sym;
    }
    if ($status && in_array($status, $validStatuses)) {
        $where[] = 'e.confirmation_status = :status';
        $params[':status'] = $status;
    }
    $whereSQL = implode(' AND ', $where);

    $stmt = $pdo->prepare("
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
            ROUND(
                CASE 
                    WHEN b.trade_date = CURDATE() THEN b.close_price
                    WHEN ltp.ltp IS NOT NULL THEN ltp.ltp
                    ELSE NULL
                END
            , 2) AS latest_price,
            ROUND(
                CASE 
                    WHEN b.trade_date = CURDATE() THEN b.close_price - b.prev_close
                    WHEN ltp.ltp IS NOT NULL THEN ltp.ltp - b.close_price
                    ELSE NULL
                END
            , 2) AS abs_change,
            ROUND(
                CASE 
                    WHEN b.trade_date = CURDATE() THEN ((b.close_price - b.prev_close) / b.prev_close) * 100
                    WHEN ltp.ltp IS NOT NULL THEN ((ltp.ltp - b.close_price) / b.close_price) * 100
                    ELSE NULL
                END
            , 2) AS daily_pct_change
        FROM event_signal_features e
        INNER JOIN nse_index_map idx ON e.symbol = idx.symbol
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
        WHERE {$whereSQL}
        ORDER BY e.event_dt DESC, e.event_signal_score DESC, e.symbol ASC
        LIMIT :limit
    ");
    foreach ($params as $key => $value) {
        $typeHint = $key === ':limit' ? PDO::PARAM_INT : PDO::PARAM_STR;
        $stmt->bindValue($key, $value, $typeHint);
    }
    
    try {
        $stmt->execute();
        $rows = $stmt->fetchAll();
        echo json_encode([
            'meta' => ['type' => 'event_radar', 'rows' => count($rows), 'generated' => date('Y-m-d H:i:s')],
            'data' => $rows,
        ]);
    } catch (PDOException $ex) {
        http_response_code(500);
        echo json_encode(['error' => $ex->getMessage()]);
    }
    exit;
}

// Event signal candidates intercept: normalized strategy candidates generated from event features.
if ($type === 'event_signals') {
    header('Content-Type: application/json; charset=utf-8');
    $tableCheck = $pdo->query("SHOW TABLES LIKE 'signal_candidates'")->fetch();
    if (!$tableCheck) {
        echo json_encode(['meta' => ['type' => 'event_signals', 'rows' => 0, 'generated' => date('Y-m-d H:i:s')], 'data' => []]);
        exit;
    }

    $sym = isset($_GET['symbol']) ? preg_replace('/[^A-Z0-9&]/', '', strtoupper($_GET['symbol'])) : null;
    $status = isset($_GET['status']) ? preg_replace('/[^a-z_]/', '', strtolower($_GET['status'])) : null;
    $strategy = isset($_GET['strategy']) ? preg_replace('/[^a-z_]/', '', strtolower($_GET['strategy'])) : null;
    $limit = isset($_GET['limit']) ? (int)$_GET['limit'] : 100;
    if ($limit < 1) { $limit = 100; }
    if ($limit > 250) { $limit = 250; }

    $where = [
        "strategy_group = 'events'",
        "signal_dt >= DATE_SUB(NOW(), INTERVAL 7 DAY)"
    ];
    $params = [':limit' => $limit];
    if ($sym) {
        $where[] = 'symbol = :symbol';
        $params[':symbol'] = $sym;
    }
    if ($status) {
        $where[] = 'signal_status = :status';
        $params[':status'] = $status;
    }
    if ($strategy) {
        $where[] = 'strategy_name = :strategy';
        $params[':strategy'] = $strategy;
    }
    $whereSQL = implode(' AND ', $where);

    $stmt = $pdo->prepare("
        SELECT
            symbol,
            strategy_name,
            timeframe,
            signal_dt,
            direction,
            signal_status,
            confidence_score,
            context_adjusted_score,
            institutional_score,
            technical_score,
            relative_score,
            event_score,
            risk_penalty,
            uncertainty_score,
            summary,
            why_now,
            failure_condition,
            evidence_json
        FROM signal_candidates
        WHERE {$whereSQL}
        ORDER BY signal_dt DESC, context_adjusted_score DESC, confidence_score DESC
        LIMIT :limit
    ");
    foreach ($params as $key => $value) {
        $typeHint = $key === ':limit' ? PDO::PARAM_INT : PDO::PARAM_STR;
        $stmt->bindValue($key, $value, $typeHint);
    }
    $stmt->execute();
    $rows = $stmt->fetchAll();
    foreach ($rows as &$row) {
        if (isset($row['evidence_json'])) {
            $decoded = json_decode($row['evidence_json'], true);
            $row['evidence'] = $decoded ?: null;
            unset($row['evidence_json']);
        }
    }
    unset($row);
    echo json_encode([
        'meta' => ['type' => 'event_signals', 'rows' => count($rows), 'generated' => date('Y-m-d H:i:s')],
        'data' => $rows,
    ]);
    exit;
}

// ── Validate type ─────────────────────────────────────────────────────────────
if (!array_key_exists($type, $queries)) {
    http_response_code(400);
    die(json_encode(['error' => "Unknown type '$type'."]));
}

// ── Execute ───────────────────────────────────────────────────────────────────
$q = $queries[$type];

// For intraday / validateintraday: return empty gracefully if table not yet created
if ($type === 'intraday' || $type === 'validateintraday') {
    $tableCheck = $pdo->query("SHOW TABLES LIKE 'intraday_signals'")->fetch();
    if (!$tableCheck) {
        header('Content-Type: application/json; charset=utf-8');
        echo json_encode(['meta' => ['type' => $type, 'rows' => 0, 'generated' => date('Y-m-d H:i:s')], 'data' => []]);
        exit;
    }
}

// For swing_intraday: return empty gracefully if table not yet created
if ($type === 'swing_intraday') {
    $tableCheck = $pdo->query("SHOW TABLES LIKE 'swing_intraday_signals'")->fetch();
    if (!$tableCheck) {
        header('Content-Type: application/json; charset=utf-8');
        echo json_encode(['meta' => ['type' => $type, 'rows' => 0, 'generated' => date('Y-m-d H:i:s')], 'data' => []]);
        exit;
    }
}

try {
    $stmt = $pdo->prepare($q['sql']);
    $stmt->execute($q['params']);
    $rows = $stmt->fetchAll();
} catch (PDOException $e) {
    http_response_code(500);
    die(json_encode(['error' => 'Query failed: ' . $e->getMessage()]));
}

if (empty($rows) && !($q['allow_empty'] ?? false)) {
    http_response_code(404);
    die(json_encode(['error' => "No data for type=$type date=$trade_date series=$series"]));
}
$rows = $rows ?: [];

// ── Output ────────────────────────────────────────────────────────────────────
if ($format === 'json') {
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode([
        'meta' => [
            'type' => $type,
            'trade_date' => $trade_date,
            'series' => $series,
            'rows' => count($rows),
            'generated' => date('Y-m-d H:i:s'),
        ],
        'data' => $rows,
    ], JSON_PRETTY_PRINT);
} else {
    // CSV — Excel Power Query friendly
    header('Content-Type: text/csv; charset=utf-8');
    header('Content-Disposition: inline; filename="nse_' . $type . '_' . $trade_date . '.csv"');

    $out = fopen('php://output', 'w');
    // Header row
    fputcsv($out, array_keys($rows[0]));
    // Data rows
    foreach ($rows as $row) {
        fputcsv($out, $row);
    }
    fclose($out);
}
