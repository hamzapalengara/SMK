<?php
/**
 * debug.php — upload to public_html/api/ temporarily to diagnose errors.
 * DELETE this file once the main API is working!
 */
error_reporting(E_ALL);
ini_set('display_errors', 1);

echo "<h2>PHP Diagnostics</h2>";

// 1. PHP version
echo "<b>PHP Version:</b> " . phpversion() . "<br>";

// 2. Check if PDO MySQL is available
echo "<b>PDO MySQL:</b> ";
echo extension_loaded('pdo_mysql') ? "✅ Available" : "❌ NOT available";
echo "<br>";

// 3. Check db_config.php path
$config_path = '/home/u159571437/nse_pipeline/db_config.php';
echo "<b>db_config.php exists at $config_path:</b> ";
echo file_exists($config_path) ? "✅ Yes" : "❌ NOT FOUND";
echo "<br>";

// 4. Try to include it
if (file_exists($config_path)) {
    require_once $config_path;
    echo "<b>db_config.php loaded:</b> ✅<br>";

    // 5. Try DB connection
    echo "<b>DB Connection:</b> ";
    try {
        $pdo = get_pdo();
        echo "✅ Connected successfully<br>";

        // 6. Test query
        $row = $pdo->query("SELECT MAX(trade_date) AS d FROM nse_bhav_data")->fetch();
        echo "<b>Latest trade_date in DB:</b> " . ($row['d'] ?? 'NULL') . "<br>";

        $cnt = $pdo->query("SELECT COUNT(*) AS c FROM stock_master")->fetch();
        echo "<b>Rows in stock_master:</b> " . $cnt['c'] . "<br>";

    } catch (Exception $e) {
        echo "❌ FAILED: " . $e->getMessage() . "<br>";
    }
} else {
    echo "<br><b>ERROR:</b> db_config.php not found.<br>";
    echo "Looked at: <code>$config_path</code><br>";
    echo "Actual home dir: <code>" . exec('echo $HOME') . "</code><br>";
}

// 7. List what's in nse_pipeline
echo "<br><b>Files in ~/nse_pipeline/:</b><br><pre>";
echo shell_exec('ls -la /home/u159571437/nse_pipeline/');
echo "</pre>";
