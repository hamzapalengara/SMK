import sys
import mysql.connector
import os
import pandas as pd
from dotenv import load_dotenv

sys.path.append("/home/u159571437/nse_pipeline/backend")
import nse_intraday_signals as nis

load_dotenv("/home/u159571437/nse_pipeline/.env")
conn = nis.get_conn()
df_raw = nis.load_todays_5m(conn)
prev_lows = nis.load_prev_day_lows(conn)
prev_highs = nis.load_prev_day_highs(conn)
prev_closes = nis.load_prev_closes(conn)
avg_vols = nis.load_avg_volume_20(conn)
avg_turn = nis.load_avg_turnover(conn)
atr14 = nis.load_atr14(conn)

df = nis.compute_per_stock(df_raw)
df = nis.add_sector_stats(df)
conn.close()

counts = {"total": 0,
          "bo_gap":0, "bo_c1":0, "bo_c2":0, "bo_c3":0, "bo_c4":0, "bo_c5":0, "bo_c6":0, "bo_c7":0,
          "bd_gap":0, "bd_c1":0, "bd_c2":0, "bd_c3":0, "bd_c4":0, "bd_c5":0, "bd_c6":0, "bd_c7":0}

for _, row in df.iterrows():
    sym = row["symbol"]
    close = row["close_price"]
    orl = row["opening_range_low"]
    orh = row["opening_range_high"]
    pct = row["pct_from_open"]
    vol = row["volume"]
    vwap = row.get("vwap")
    sector_pct = row.get("sector_pct_from_open")
    sector_orl_pct = row.get("sector_orl_pct")
    sector_orh_pct = row.get("sector_orh_pct")
    adv_dec = row.get("adv_dec_ratio")
    sector_pct_pos = row.get("sector_pct_positive")
    prev_close = prev_closes.get(sym)
    avg_vol = avg_vols.get(sym)
    avg_turnover = avg_turn.get(sym)
    atr14_val = atr14.get(sym)

    if avg_turnover is None or avg_turnover < nis.AVG_TURNOVER_MIN_LACS:
        continue
    if atr14_val is not None and atr14_val/close*100 < nis.ATR_MIN_PCT:
        continue

    gap_pct = None
    if prev_close:
        gap_pct = (row["open_price"] - prev_close)/prev_close*100
        if abs(gap_pct) > nis.GAP_EXTREME_PCT: continue

    counts["total"] += 1
    volume_ratio = vol / avg_vol if avg_vol else None

    # BO Check
    bo_gap = (gap_pct is None) or (nis.GAP_MIN_PCT <= gap_pct <= nis.GAP_MAX_PCT)
    bo_c1 = close > orh
    bo_c2 = (pd.notna(sector_pct) and pd.notna(sector_orh_pct) and float(sector_pct) > float(sector_orh_pct))
    bo_c3 = pd.notna(sector_pct) and pct > float(sector_pct) + nis.SECTOR_RS_BUFFER
    bo_c4 = (pd.notna(adv_dec) and float(adv_dec) > nis.BREAKOUT_ADV_DEC_MIN and (pd.isna(sector_pct_pos) or float(sector_pct_pos) >= nis.SECTOR_PCT_POSITIVE_MIN))
    bo_c5 = volume_ratio is not None and volume_ratio > nis.VOLUME_RATIO_MIN
    bo_c6 = pct < nis.BREAKOUT_MOMENTUM_CAP
    bo_c7 = (vwap is not None and close > vwap and (close-vwap)/vwap*100 < nis.VWAP_MAX_DIST_PCT)

    if not bo_gap: counts["bo_gap"]+=1
    if not bo_c1: counts["bo_c1"]+=1
    if not bo_c2: counts["bo_c2"]+=1
    if not bo_c3: counts["bo_c3"]+=1
    if not bo_c4: counts["bo_c4"]+=1
    if not bo_c5: counts["bo_c5"]+=1
    if not bo_c6: counts["bo_c6"]+=1
    if not bo_c7: counts["bo_c7"]+=1

    # BD Check
    bd_gap = (gap_pct is None) or (-nis.GAP_MAX_PCT <= gap_pct <= -nis.GAP_MIN_PCT)
    bd_c1 = close < orl
    bd_c2 = (pd.notna(sector_pct) and pd.notna(sector_orl_pct) and float(sector_pct) < float(sector_orl_pct))
    bd_c3 = pd.notna(sector_pct) and pct < float(sector_pct) - nis.SECTOR_RS_BUFFER
    bd_c4 = (pd.notna(adv_dec) and float(adv_dec) < nis.ADV_DEC_MAX and (pd.isna(sector_pct_pos) or float(sector_pct_pos) <= nis.SECTOR_PCT_POSITIVE_MAX))
    bd_c5 = volume_ratio is not None and volume_ratio > nis.VOLUME_RATIO_MIN
    bd_c6 = pct > nis.MOMENTUM_FLOOR
    bd_c7 = vwap is not None and close < vwap

    if not bd_gap: counts["bd_gap"]+=1
    if not bd_c1: counts["bd_c1"]+=1
    if not bd_c2: counts["bd_c2"]+=1
    if not bd_c3: counts["bd_c3"]+=1
    if not bd_c4: counts["bd_c4"]+=1
    if not bd_c5: counts["bd_c5"]+=1
    if not bd_c6: counts["bd_c6"]+=1
    if not bd_c7: counts["bd_c7"]+=1

for k, v in counts.items():
    if k == "total":
        print(f"Total Eligible Candidates: {v}")
    else:
        print(f"Failed {k}: {v} ({(v/counts['total']*100):.1f}%)")
