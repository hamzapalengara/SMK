"""Show per-cap-bucket breakdown of condition pass/fail for today."""
import pandas as pd
from dotenv import load_dotenv
load_dotenv()
from nse_signals import (load_data, CAP_THRESHOLDS, MIN_DAYS_ABOVE,
                          CONSOLIDATION_PCT, DEL_PCT_MIN_RATIO, SMA20_MIN_SLOPE,
                          MIN_PERIODS_5, MIN_PERIODS_30)

df = load_data()
latest = df['trade_date'].max()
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

    c1 = r.del_ratio  >= t['del']
    c2 = r.vol_ratio  >= t['vol']
    c3 = r.del_days   >= MIN_DAYS_ABOVE
    c4 = r.vol_days   >= MIN_DAYS_ABOVE
    c5 = abs(r.pct_5d) < CONSOLIDATION_PCT
    c6 = (not pd.isna(r.del_pct_r)) and r.del_pct_r >= DEL_PCT_MIN_RATIO
    c8 = (not pd.isna(r.atr_r))     and r.atr_r < 1.5
    is_buy = r.close_pos >= 0.5
    c9 = (not is_buy) or pd.isna(r.sma_slp) or r.sma_slp >= SMA20_MIN_SLOPE

    core_pass = c1 and c2 and c3 and c4 and c5
    results.append({
        'symbol': symbol, 'cap': index_label,
        'c1': c1, 'c2': c2, 'c3': c3, 'c4': c4, 'c5': c5,
        'c6': c6, 'c8': c8, 'c9': c9,
        'core': core_pass, 'all': core_pass and c6 and c8 and c9,
        'del_r': r.del_ratio, 'vol_r': r.vol_ratio,
        'del_pct_r': r.del_pct_r, 'atr_r': r.atr_r, 'sma': r.sma_slp,
    })

df_r = pd.DataFrame(results)

# Summary per cap bucket
print("\n=== ACTIVE SIGNALS BY CAP BUCKET ===")
for cap in ['N50','NXT50','MIDCAP','SMLCAP','N500','OTHER']:
    sub = df_r[df_r['cap'] == cap]
    active = sub[sub['all']]
    core   = sub[sub['core']]
    print(f"  {cap:8s}: {len(active):3d} active  |  {len(core):3d} pass core (C1-C5)  |  {len(sub):4d} total")

print("\n=== STOCKS PASSING CORE (C1-C5) BUT FAILING NEW CONDITIONS ===")
near = df_r[df_r['core'] & ~df_r['all']].sort_values('cap')
print(f"Total: {len(near)}")
for cap in ['N50','NXT50','MIDCAP','SMLCAP','N500','OTHER']:
    sub = near[near['cap'] == cap]
    if sub.empty: continue
    print(f"\n  {cap} ({len(sub)} stocks):")
    for _, row in sub.iterrows():
        fails = []
        if not row.c6: fails.append(f"del_pct={row.del_pct_r:.3f}<1.0")
        if not row.c8: fails.append(f"ATR={row.atr_r:.2f}>=1.5")
        if not row.c9: fails.append(f"SMA={row.sma:.1f}%<{SMA20_MIN_SLOPE}%")
        print(f"    {row.symbol:15s}  del={row.del_r:.2f}  vol={row.vol_r:.2f}  FAIL: {', '.join(fails)}")
