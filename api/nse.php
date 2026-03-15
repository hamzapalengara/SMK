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
$type = $_GET['type'] ?? 'result';
$series = $_GET['series'] ?? 'EQ';
$format = $_GET['format'] ?? 'csv';
$date = $_GET['date'] ?? null;   // YYYY-MM-DD or null for latest

// Sanitise
$type = preg_replace('/[^a-z]/', '', strtolower($type));
$series = preg_replace('/[^A-Z0-9]/', '', strtoupper($series));
$format = $format === 'json' ? 'json' : 'csv';
if ($date && !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date))
    $date = null;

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
                  AND signal_active = 1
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

    // ── SIGNALS: latest signal status for all tracked stocks ──────────────────
    // Shows del_ratio, vol_ratio and whether each stock is active today.
    'signals' => [
        'sql' => "
            SELECT
                s.symbol,
                s.trade_date,
                ROUND(s.avg_del_5,  2)  AS avg_del_5,
                ROUND(s.avg_del_30, 2)  AS avg_del_30,
                ROUND(s.avg_vol_5,  2)  AS avg_vol_5,
                ROUND(s.avg_vol_30, 2)  AS avg_vol_30,
                ROUND(s.del_ratio,  4)  AS del_ratio,
                ROUND(s.vol_ratio,  4)  AS vol_ratio,
                s.signal_active,
                s.days_available
            FROM stock_signals s
            WHERE s.trade_date = (SELECT MAX(trade_date) FROM stock_signals)
              AND s.symbol NOT LIKE '%ETF%'
              AND s.symbol NOT LIKE '%BEES%'
              AND s.symbol NOT LIKE 'SETF%'
            ORDER BY s.del_ratio DESC
        ",
        'params' => [],
    ],

];

// ── Validate type ─────────────────────────────────────────────────────────────
if (!array_key_exists($type, $queries)) {
    http_response_code(400);
    die(json_encode(['error' => "Unknown type '$type'. Use: result, analysis, delivery, dates, signals, master"]));
}

// ── Execute ───────────────────────────────────────────────────────────────────
try {
    $q = $queries[$type];
    $stmt = $pdo->prepare($q['sql']);
    $stmt->execute($q['params']);
    $rows = $stmt->fetchAll();
} catch (PDOException $e) {
    http_response_code(500);
    die(json_encode(['error' => 'Query failed: ' . $e->getMessage()]));
}

if (empty($rows)) {
    http_response_code(404);
    die(json_encode(['error' => "No data for type=$type date=$trade_date series=$series"]));
}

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
