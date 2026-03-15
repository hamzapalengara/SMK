"""
extract_master.py
─────────────────
Reads swing.xlsx and extracts the stock master data (symbol + free float
+ company name) from the RESULT and Analysis sheets, then:
  1. Prints a summary
  2. Saves master_data.sql for uploading to MySQL
  3. Saves master_data.csv as a backup

Run locally:
    python extract_master.py
"""

import pandas as pd
import os

EXCEL_PATH = os.path.join(os.path.dirname(__file__), "..", "swing.xlsx")
OUTPUT_SQL  = os.path.join(os.path.dirname(__file__), "master_data.sql")
OUTPUT_CSV  = os.path.join(os.path.dirname(__file__), "master_data.csv")


def extract_free_float() -> pd.DataFrame:
    """
    Pull symbol + free_float from the RESULT sheet (most reliable source).
    Company name defaults to symbol — can be updated manually in the DB later.
    """
    xls = pd.ExcelFile(EXCEL_PATH)

    result = pd.read_excel(xls, sheet_name="RESULT", header=0)
    result.columns = [c.strip() for c in result.columns]

    ff = result[["SYMBOL", "FREE FLOAT"]].copy()
    ff.columns = ["symbol", "free_float"]
    ff["symbol"]     = ff["symbol"].str.strip()
    ff["free_float"] = pd.to_numeric(ff["free_float"], errors="coerce")
    ff = ff.dropna(subset=["symbol", "free_float"])

    # Use symbol as the company name placeholder
    ff["company_name"] = ff["symbol"]

    ff = ff.sort_values("symbol").reset_index(drop=True)
    print(f"Extracted {len(ff)} stocks with free float data.")
    print(ff.head(10).to_string(index=False))
    return ff


def write_sql(master: pd.DataFrame):
    lines = [
        "-- stock_master seed data",
        "-- Generated from swing.xlsx",
        "--",
        "INSERT INTO stock_master (symbol, company_name, free_float)",
        "VALUES",
    ]

    rows = []
    for _, row in master.iterrows():
        sym  = row["symbol"].replace("'", "\\'")
        name = str(row["company_name"]).replace("'", "\\'")
        ff   = float(row["free_float"])
        rows.append(f"  ('{sym}', '{name}', {ff:.2f})")

    lines.append(",\n".join(rows))
    lines.append(
        "ON DUPLICATE KEY UPDATE\n"
        "  company_name = VALUES(company_name),\n"
        "  free_float   = VALUES(free_float),\n"
        "  updated_at   = CURRENT_TIMESTAMP;"
    )

    sql = "\n".join(lines)
    with open(OUTPUT_SQL, "w", encoding="utf-8") as f:
        f.write(sql)
    print(f"\n✅  SQL written to: {OUTPUT_SQL}")


def write_csv(master: pd.DataFrame):
    master.to_csv(OUTPUT_CSV, index=False)
    print(f"✅  CSV written to: {OUTPUT_CSV}")


if __name__ == "__main__":
    master = extract_free_float()
    write_sql(master)
    write_csv(master)
