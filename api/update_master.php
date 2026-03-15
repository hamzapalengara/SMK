<?php
/**
 * update_master.php
 * ──────────────────
 * Accepts a POST request with JSON payload of symbol → free_float updates
 * and upserts them into stock_master.
 *
 * Called by the Excel VBA macro "Sync Free Float to DB".
 *
 * POST body (JSON):
 *   {
 *     "key": "smk_update_2026",
 *     "rows": [
 *       {"symbol": "RELIANCE", "free_float": 420000000},
 *       {"symbol": "TCS",      "free_float": 185000000}
 *     ]
 *   }
 *
 * Response (JSON):
 *   {"status": "ok", "updated": 2, "errors": []}
 */

require_once '/home/u159571437/nse_pipeline/db_config.php';

header('Content-Type: application/json; charset=utf-8');
header('Access-Control-Allow-Origin: *');
header('Access-Control-Allow-Methods: POST, OPTIONS');
header('Access-Control-Allow-Headers: Content-Type');

// Handle CORS preflight
if ($_SERVER['REQUEST_METHOD'] === 'OPTIONS') {
    http_response_code(200);
    exit;
}

// Only accept POST
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    http_response_code(405);
    die(json_encode(['status' => 'error', 'message' => 'POST only']));
}

// ── Parse body ────────────────────────────────────────────────────────────────
$body = file_get_contents('php://input');
$data = json_decode($body, true);

if (json_last_error() !== JSON_ERROR_NONE || !is_array($data)) {
    http_response_code(400);
    die(json_encode(['status' => 'error', 'message' => 'Invalid JSON body']));
}

// ── API key check ─────────────────────────────────────────────────────────────
// Change this key to something only you know
define('UPDATE_API_KEY', 'smk_update_2026');

if (($data['key'] ?? '') !== UPDATE_API_KEY) {
    http_response_code(401);
    die(json_encode(['status' => 'error', 'message' => 'Unauthorized']));
}

// ── Validate rows ─────────────────────────────────────────────────────────────
$rows = $data['rows'] ?? [];
$errors = [];
$valid = [];

foreach ($rows as $i => $row) {
    $symbol = trim($row['symbol'] ?? '');
    $ff = $row['free_float'] ?? null;
    $company = trim($row['company_name'] ?? '');

    if ($symbol === '') {
        $errors[] = "Row $i: missing symbol";
        continue;
    }
    if (!is_numeric($ff) || $ff <= 0) {
        $errors[] = "Row $i ($symbol): invalid free_float";
        continue;
    }

    $valid[] = [
        'symbol' => strtoupper($symbol),
        'free_float' => (float) $ff,
        'company_name' => $company ?: strtoupper($symbol),
    ];
}

if (empty($valid)) {
    http_response_code(400);
    die(json_encode(['status' => 'error', 'message' => 'No valid rows to update', 'errors' => $errors]));
}

// ── Upsert into stock_master ──────────────────────────────────────────────────
try {
    $pdo = get_pdo();
    $sql = "
        INSERT INTO stock_master (symbol, company_name, free_float)
        VALUES (:symbol, :company_name, :free_float)
        ON DUPLICATE KEY UPDATE
            company_name = VALUES(company_name),
            free_float   = VALUES(free_float),
            updated_at   = CURRENT_TIMESTAMP
    ";
    $stmt = $pdo->prepare($sql);

    $updated = 0;
    foreach ($valid as $row) {
        $stmt->execute([
            ':symbol' => $row['symbol'],
            ':company_name' => $row['company_name'],
            ':free_float' => $row['free_float'],
        ]);
        $updated++;
    }

    echo json_encode([
        'status' => 'ok',
        'updated' => $updated,
        'errors' => $errors,
    ]);

} catch (PDOException $e) {
    http_response_code(500);
    die(json_encode(['status' => 'error', 'message' => $e->getMessage()]));
}
