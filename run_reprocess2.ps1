$SQL = "DELETE FROM event_intelligence WHERE symbol IN ('UBL', 'RITES'); DELETE FROM event_signal_features WHERE symbol IN ('UBL', 'RITES');"
$B64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($SQL))
$sshCommand = "cd nse_pipeline && source .env && echo $B64 | base64 -d > clear.sql && mysql -u `$DB_USER -p`$DB_PASSWORD `$DB_NAME < clear.sql && rm clear.sql && bash run_news_pipeline.sh"
ssh -p 65002 u159571437@srv1127.hstgr.io $sshCommand
