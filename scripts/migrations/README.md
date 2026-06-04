# Database Migrations

SQL files in this folder define schema changes for the SMK Screener database.

Run migrations manually through phpMyAdmin or a MySQL client until an automated migration runner is added.

Recommended order:

1. `001_create_signal_platform_tables.sql`
2. `002_create_base_support_tables.sql`
3. `003_create_news_event_tables.sql`
