"""Show what's blocking WATCH stocks from becoming active signals."""
import pandas as pd
from dotenv import load_dotenv
load_dotenv()
from nse_signals import (load_data, CAP_THRESHOLDS, MIN_DAYS_ABOVE,
                          CONSOLIDATION_PCT, DEL_PCT_MIN_RATIO, SMA20_MIN_SLOPE,
                          MIN_PERIODS_5, MIN_PERIODS_30)

df = load_data()
results = []

for symbol, group in df.groupby('symbol'):
    g = group.sort_values('trade_date').reset_index(drop=True)
    for col in ('open_price','high_price','low_price','close_price','deliv_qty','ttl_trd_qty'):
        g[col] = g[col].astype(float)

    index_label = str(g['index_label'].iloc[-1])
    t = CAP_THRESHOLDS.get(index_label, CAP_THRESHOLDS['OTHER'])

    g['avg_del_5']  = g['deliv_qty'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['avg_del_30'] = g['deliv_qty'].rolling(30, min_periods=MIN_PERIODS_30).mean()
    g['avg_vol_5']  = g['ttl_trd_qty'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['avg_vol_30'] = g['ttl_trd_qty'].rolling(30, min_periods=MIN_PERIODS_30).mean()
    g['del_ratio']  = (g['avg_del_5']  / g['avg_del_30'].replace(0, pd.NA)).round(4)
    g['vol_ratio']  = (g['avg_vol_5']  / g['avg_vol_30'].replace(0, pd.NA)).round(4)
    g['_del_above'] = ((g['deliv_qty']   > g['avg_del_30']) & g['avg_del_30'].notna()).astype(int)
    g['_vol_above'] = ((g['ttl_trd_qty'] > g['avg_vol_30']) & g['avg_vol_30'].notna()).astype(int)
    g['del_days']   = g['_del_above'].rolling(5, min_periods=MIN_PERIODS_5).sum()
    g['vol_days']   = g['_vol_above'].rolling(5, min_periods=MIN_PERIODS_5).sum()
    g['pct_5d']     = ((g['close_price'] - g['close_price'].shift(5)) / g['close_price'].shift(5) * 100).round(2)
    day_range       = (g['high_price'] - g['low_price']).clip(lower=0.01)
    g['close_pos']  = ((g['close_price'] - g['low_price']) / day_range).round(4)
    g['_del_pct']   = g['deliv_qty'] / g['ttl_trd_qty'].replace(0, pd.NA)
    g['_dp5']       = g['_del_pct'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['_dp30']      = g['_del_pct'].rolling(30, min_periods=MIN_PERIODS_30).mean()
    g['del_pct_r']  = (g['_dp5'] / g['_dp30'].replace(0, pd.NA)).round(4)
    g['_rng']       = (g['high_price'] - g['low_price']) / g['close_price'].replace(0, pd.NA)
    g['_atr5']      = g['_rng'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['_atr20']     = g['_rng'].rolling(20, min_periods=10).mean()
    g['atr_r']      = (g['_atr5'] / g['_atr20'].replace(0, pd.NA)).round(4)
    g['_sma20']     = g['close_price'].rolling(20, min_periods=10).mean()
    g['sma_slp']    = ((g['_sma20'] - g['_sma20'].shift(5)) / g['_sma20'].shift(5) * 100).round(2)

    r = g.iloc[-1]
    if pd.isna(r.del_ratio): continue

    # Only look at WATCH stocks (ratio above 70% of threshold)
    near_del = t['del'] * 0.70
    near_vol = t['vol'] * 0.70
    if not (r.del_ratio >= near_del and r.vol_ratio >= near_vol): continue

    c1 = r.del_ratio  >= t['del']
    c2 = r.vol_ratio  >= t['vol']
    c3 = r.del_days   >= MIN_DAYS_ABOVE
    c4 = r.vol_days   >= MIN_DAYS_ABOVE
    c5 = abs(r.pct_5d) < CONSOLIDATION_PCT

    # Skip already active
    if c1 and c2 and c3 and c4 and c5: continue

    # Figure out what's blocking
    blockers = []
    if not c1: blockers.append(f'del_ratio={r.del_ratio:.2f}<{t["del"]}')
    if not c2: blockers.append(f'vol_ratio={r.vol_ratio:.2f}<{t["vol"]}')
    if not c3: blockers.append(f'del_days={int(r.del_days) if not pd.isna(r.del_days) else "?"}<{MIN_DAYS_ABOVE}')
    if not c4: blockers.append(f'vol_days={int(r.vol_days) if not pd.isna(r.vol_days) else "?"}<{MIN_DAYS_ABOVE}')
    if not c5: blockers.append(f'pct_5d={r.pct_5d:.1f}%')

    results.append({
        'symbol': symbol, 'cap': index_label,
        'del_r': r.del_ratio, 'vol_r': r.vol_ratio,
        'del_d': r.del_days, 'vol_d': r.vol_days,
        'pct5d': r.pct_5d,
        'c1':c1,'c2':c2,'c3':c3,'c4':c4,'c5':c5,
        'blockers': ', '.join(blockers)
    })

df_r = pd.DataFrame(results)

# Count by blocker type
print(f"\nTotal WATCH stocks not reaching core: {len(df_r)}\n")
print("=== BLOCKER FREQUENCY ===")
only_c1  = df_r[~df_r.c1 &  df_r.c2 &  df_r.c3 &  df_r.c4 &  df_r.c5]
only_c2  = df_r[ df_r.c1 & ~df_r.c2 &  df_r.c3 &  df_r.c4 &  df_r.c5]
only_c3  = df_r[ df_r.c1 &  df_r.c2 & ~df_r.c3 &  df_r.c4 &  df_r.c5]
only_c4  = df_r[ df_r.c1 &  df_r.c2 &  df_r.c3 & ~df_r.c4 &  df_r.c5]
only_c5  = df_r[ df_r.c1 &  df_r.c2 &  df_r.c3 &  df_r.c4 & ~df_r.c5]
c3c4     = df_r[ df_r.c1 &  df_r.c2 & ~df_r.c3 & ~df_r.c4 &  df_r.c5]
c1c2     = df_r[~df_r.c1 & ~df_r.c2]
print(f"  Only del_ratio below threshold (C1):     {len(only_c1)}")
print(f"  Only vol_ratio below threshold (C2):     {len(only_c2)}")
print(f"  Only del_days < {MIN_DAYS_ABOVE} (C3):              {len(only_c3)}")
print(f"  Only vol_days < {MIN_DAYS_ABOVE} (C4):              {len(only_c4)}")
print(f"  Only pct_5d >= {CONSOLIDATION_PCT}% (C5):           {len(only_c5)}")
print(f"  Both C3 and C4 (consistency):            {len(c3c4)}")
print(f"  Both C1 and C2 (ratio not there yet):    {len(c1c2)}")

# Stocks that would qualify if we use 4/5 instead of 5/5
c3_relaxed = df_r[df_r.c1 & df_r.c2 & (df_r.del_d >= 4) & (df_r.vol_d >= 4) & df_r.c5]
print(f"\n=== IF consistency relaxed to 4/5: {len(c3_relaxed)} more stocks would pass core ===")
for cap in ['N50','NXT50','MIDCAP','SMLCAP','N500','OTHER']:
    sub = c3_relaxed[c3_relaxed.cap == cap]
    if not sub.empty:
        names = ', '.join(sub.symbol.tolist())
        print(f"  {cap}: {names}")

# Stocks blocked only by C5 (consolidation)
print(f"\n=== IF consolidation relaxed to 5%: {len(only_c5)} more stocks would pass core ===")
for cap in ['N50','NXT50','MIDCAP','SMLCAP','N500','OTHER']:
    sub = only_c5[only_c5.cap == cap]
    if not sub.empty:
        names = ', '.join(f"{r.symbol}({r.pct5d:.1f}%)" for _, r in sub.iterrows())
        print(f"  {cap}: {names}")
