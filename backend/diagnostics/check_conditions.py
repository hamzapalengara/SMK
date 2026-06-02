"""
Diagnostic: show all condition pass/fail for C1-passing stocks at 09:30 today.
Run: python3 check_conditions.py
"""
import os
from dotenv import load_dotenv
import mysql.connector
from collections import defaultdict
import pandas as pd
load_dotenv()

conn = mysql.connector.connect(
    host=os.environ['DB_HOST'],
    port=int(os.environ.get('DB_PORT', 3306)),
    database=os.environ['DB_NAME'],
    user=os.environ['DB_USER'],
    password=os.environ['DB_PASSWORD'],
)
cursor = conn.cursor(dictionary=True)

# All 09:20, 09:25, 09:30 bars for today with sector
cursor.execute("""
    SELECT i.symbol, i.dt, i.open, i.high, i.low, i.close, i.volume,
           COALESCE(m.sector, '') AS sector
    FROM intraday_ohlcv i
    LEFT JOIN nse_index_map m ON i.symbol = m.symbol
    WHERE i.tf='5m' AND DATE(i.dt) = CURDATE()
      AND TIME(i.dt) IN ('09:20:00','09:25:00','09:30:00')
    ORDER BY i.symbol, i.dt
""")
rows = cursor.fetchall()
stocks = defaultdict(dict)
for r in rows:
    t = str(r['dt'])[11:16]
    stocks[r['symbol']][t] = r

# avg volume
cursor.execute("""
    SELECT symbol, ROUND(AVG(volume)) AS avg_vol
    FROM (
        SELECT symbol, volume,
               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY dt DESC) AS rn
        FROM intraday_ohlcv
        WHERE tf='5m' AND DATE(dt) < CURDATE() AND volume > 0
    ) t WHERE rn <= 20 GROUP BY symbol
""")
avg_vols = {r['symbol']: float(r['avg_vol']) for r in cursor.fetchall()}

# prev close, avg turnover
cursor.execute("""
    SELECT symbol, close_price, turnover_lacs
    FROM nse_bhav_data
    WHERE series='EQ' AND trade_date = (
        SELECT MAX(trade_date) FROM nse_bhav_data WHERE series='EQ' AND trade_date < CURDATE()
    )
""")
prev_data = {r['symbol']: r for r in cursor.fetchall()}

cursor.execute("""
    SELECT symbol, AVG(turnover_lacs) AS avg_turn
    FROM (
        SELECT symbol, turnover_lacs,
               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
        FROM nse_bhav_data
        WHERE series='EQ' AND trade_date < CURDATE() AND turnover_lacs > 0
    ) t WHERE rn <= 20 GROUP BY symbol
""")
avg_turns = {r['symbol']: float(r['avg_turn']) for r in cursor.fetchall()}

cursor.close()

# Build per-stock summary
summaries = []
for sym, bars in stocks.items():
    b20 = bars.get('09:20')
    b25 = bars.get('09:25')
    b30 = bars.get('09:30')
    if not (b20 and b25 and b30):
        continue
    opn  = float(b20['open'])
    orl  = min(float(b20['low']), float(b25['low']))
    orh  = max(float(b20['high']), float(b25['high']))
    c30  = float(b30['close'])
    vol  = int(b30['volume'])
    avg  = avg_vols.get(sym, 0)
    vrat = vol / avg if avg else 0
    pct  = (c30 - opn) / opn * 100
    sector = b20.get('sector', '')

    prev  = prev_data.get(sym, {})
    prev_close = float(prev.get('close_price', 0) or 0)
    gap_pct = (opn - prev_close) / prev_close * 100 if prev_close else None
    avg_turn = avg_turns.get(sym, 0)

    summaries.append({
        'sym': sym, 'sector': sector, 'opn': opn, 'orl': orl, 'orh': orh,
        'c30': c30, 'pct': pct, 'vol': vol, 'vrat': vrat,
        'gap_pct': gap_pct, 'avg_turn': avg_turn,
    })

# Compute sector stats
df = pd.DataFrame(summaries)
if df.empty:
    print("No data")
    conn.close()
    exit()

sector_grp = df[df['sector'] != ''].groupby('sector')
sector_pct = sector_grp['pct'].mean()
sector_orl = sector_grp['orl'].apply(lambda x: ((x - df.loc[x.index, 'opn']) / df.loc[x.index, 'opn'] * 100).mean())
sector_orh = sector_grp['orh'].apply(lambda x: ((x - df.loc[x.index, 'opn']) / df.loc[x.index, 'opn'] * 100).mean())
sector_adr = sector_grp['pct'].apply(lambda x: (x > 0).sum() / max((x <= 0).sum(), 1))
sector_pos = sector_grp['pct'].apply(lambda x: (x > 0).mean())

# Print C1-passing breakout stocks with all conditions
print("\n=== BREAKOUT (C1 pass: c30 > ORH) ===")
print(f"{'Symbol':<12} {'Sector':<22} {'Gap%':>5} {'%Opn':>5} {'VolR':>5} {'Turn':>6} | C1  C2  C3  C4  C5  C6  C7  | Result")
print('-'*110)

for _, r in df.iterrows():
    sym = r['sym']
    if r['c30'] <= r['orh']:
        continue  # only C1 passing breakouts

    s = r['sector']
    sp  = sector_pct.get(s)
    sorh = sector_orh.get(s)
    sorl = sector_orl.get(s)
    adr = sector_adr.get(s)
    pos = sector_pos.get(s)

    c1 = r['c30'] > r['orh']
    c2 = sp is not None and sorh is not None and float(sp) > float(sorh)
    c3 = sp is not None and r['pct'] > float(sp) + 0.3
    c4 = adr is not None and float(adr) > 1.2 and (pos is None or float(pos) >= 0.6)
    c5 = r['vrat'] > 1.5
    c6 = r['pct'] < 6.0
    c7 = True  # skip vwap here (need full bar data)
    gap_ok = r['gap_pct'] is None or (0.5 <= r['gap_pct'] <= 2.0)
    turn_ok = r['avg_turn'] >= 5000

    result = 'SIGNAL' if all([c1,c2,c3,c4,c5,c6,gap_ok,turn_ok]) else 'no'
    gap_str = f"{r['gap_pct']:.2f}" if r['gap_pct'] is not None else 'n/a'

    def p(b): return 'Y' if b else 'N'
    print(f"{sym:<12} {s[:21]:<22} {gap_str:>5} {r['pct']:>5.2f} {r['vrat']:>5.2f} {r['avg_turn']:>6.0f} | {p(c1)}    {p(c2)}   {p(c3)}   {p(c4)}   {p(c5)}   {p(c6)}   {p(c7)}   | {result}  gap={'Y' if gap_ok else 'N'} turn={'Y' if turn_ok else 'N'}")

print("\n=== BREAKDOWN (C1 pass: c30 < ORL) ===")
print(f"{'Symbol':<12} {'Sector':<22} {'Gap%':>5} {'%Opn':>5} {'VolR':>5} {'Turn':>6} | C1  C2  C3  C4  C5  C6  C7  | Result")
print('-'*110)

for _, r in df.iterrows():
    sym = r['sym']
    if r['c30'] >= r['orl']:
        continue

    s = r['sector']
    sp   = sector_pct.get(s)
    sorl = sector_orl.get(s)
    adr  = sector_adr.get(s)
    pos  = sector_pos.get(s)

    c1 = r['c30'] < r['orl']
    c2 = sp is not None and sorl is not None and float(sp) < float(sorl)
    c3 = sp is not None and r['pct'] < float(sp) - 0.3
    c4 = adr is not None and float(adr) < 1.2 and (pos is None or float(pos) <= 0.4)
    c5 = r['vrat'] > 1.5
    c6 = r['pct'] > -6.0
    c7 = True
    gap_ok = r['gap_pct'] is None or (-2.0 <= r['gap_pct'] <= -0.5)
    turn_ok = r['avg_turn'] >= 5000

    result = 'SIGNAL' if all([c1,c2,c3,c4,c5,c6,gap_ok,turn_ok]) else 'no'
    gap_str = f"{r['gap_pct']:.2f}" if r['gap_pct'] is not None else 'n/a'

    def p(b): return 'Y' if b else 'N'
    print(f"{sym:<12} {s[:21]:<22} {gap_str:>5} {r['pct']:>5.2f} {r['vrat']:>5.2f} {r['avg_turn']:>6.0f} | {p(c1)}    {p(c2)}   {p(c3)}   {p(c4)}   {p(c5)}   {p(c6)}   {p(c7)}   | {result}  gap={'Y' if gap_ok else 'N'} turn={'Y' if turn_ok else 'N'}")

conn.close()
