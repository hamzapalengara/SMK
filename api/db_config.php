<?php
/**
 * db_config.php
 * Lives OUTSIDE public_html (private, not web-accessible).
 * Path: /home/u159571437/nse_pipeline/db_config.php
 */
define('DB_HOST',     '127.0.0.1');
define('DB_PORT',     3306);
define('DB_NAME',     'u159571437_smkdata');
define('DB_USER',     'u159571437_smkdata');
define('DB_PASS',     'Smkdata@123');
define('DB_CHARSET',  'utf8mb4');

function get_pdo(): PDO {
    $dsn = sprintf(
        'mysql:host=%s;port=%d;dbname=%s;charset=%s',
        DB_HOST, DB_PORT, DB_NAME, DB_CHARSET
    );
    $opts = [
        PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        PDO::ATTR_TIMEOUT            => 10,
    ];
    return new PDO($dsn, DB_USER, DB_PASS, $opts);
}
