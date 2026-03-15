#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
#  server_setup.sh
#  Run this ONCE via Hostinger SSH terminal to set up the Python environment.
#
#  SSH into your server first:
#    ssh u159571437@srv1127.hstgr.io
#
#  Then run:
#    bash server_setup.sh
# ─────────────────────────────────────────────────────────────────────────────

set -e  # Exit on any error

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "📂 Working directory: $SCRIPT_DIR"

# ── 1. Create a Python virtual environment ───────────────────────────────────
echo ""
echo "🐍 Creating Python virtual environment..."
python3 -m venv "$SCRIPT_DIR/venv"
echo "   ✅ venv created at $SCRIPT_DIR/venv"

# ── 2. Upgrade pip inside venv ───────────────────────────────────────────────
echo ""
echo "⬆️  Upgrading pip..."
"$SCRIPT_DIR/venv/bin/pip" install --upgrade pip --quiet

# ── 3. Install Python dependencies ───────────────────────────────────────────
echo ""
echo "📦 Installing dependencies from requirements.txt..."
"$SCRIPT_DIR/venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"
echo "   ✅ Dependencies installed."

# ── 4. Create the MySQL table ─────────────────────────────────────────────────
echo ""
echo "🗄️  Creating MySQL table nse_bhav_data..."
"$SCRIPT_DIR/venv/bin/python" "$SCRIPT_DIR/setup_db.py"

# ── 5. Do a dry run to verify everything works ───────────────────────────────
echo ""
echo "🧪 Running dry-run (no DB write)..."
"$SCRIPT_DIR/venv/bin/python" "$SCRIPT_DIR/nse_fetcher.py" --dry-run

echo ""
echo "════════════════════════════════════════════════════════════"
echo "✅  Setup complete!"
echo ""
echo "Your cron job command to add in hPanel → Cron Jobs:"
echo ""
echo "  $SCRIPT_DIR/venv/bin/python $SCRIPT_DIR/nse_fetcher.py"
echo ""
echo "Recommended schedule: every weekday at 13:30 UTC (= 19:00 IST)"
echo "Cron expression: 30 13 * * 1-5"
echo "════════════════════════════════════════════════════════════"
