"""Quick diagnostic: show per-condition pass/fail for specific symbols."""
import pandas as pd
from dotenv import load_dotenv
load_dotenv()
from nse_signals import (load_data, CAP_THRESHOLDS, MIN_DAYS_ABOVE,
                          CONSOLIDATION_PCT, DEL_PCT_MIN_RATIO, SMA20_MIN_SLOPE,
                          MIN_PERIODS_5, MIN_PERIODS_30)

df = load_data()
targets = ['BAJAJFINSV', 'BAJAJHFL', 'BAJFINANCE', 'ITCHOTELS']

for symbol in targets:
    g = df[df['symbol'] == symbol].sort_values('trade_date').reset_index(drop=True)
    for col in ('open_price', 'high_price', 'low_price', 'close_price', 'deliv_qty', 'ttl_trd_qty'):
        g[col] = g[col].astype(float)

    index_label = str(g['index_label'].iloc[-1])
    t = CAP_THRESHOLDS.get(index_label, CAP_THRESHOLDS['OTHER'])

    g['avg_del_5']  = g['deliv_qty'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['avg_del_30'] = g['deliv_qty'].rolling(30, min_periods=MIN_PERIODS_30).mean()
    g['avg_vol_5']  = g['ttl_trd_qty'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['avg_vol_30'] = g['ttl_trd_qty'].rolling(30, min_periods=MIN_PERIODS_30).mean()
    g['del_ratio']  = (g['avg_del_5']  / g['avg_del_30'].replace(0, pd.NA)).round(4)
    g['vol_ratio']  = (g['avg_vol_5']  / g['avg_vol_30'].replace(0, pd.NA)).round(4)

    g['_del_above']       = ((g['deliv_qty']   > g['avg_del_30']) & g['avg_del_30'].notna()).astype(int)
    g['_vol_above']       = ((g['ttl_trd_qty'] > g['avg_vol_30']) & g['avg_vol_30'].notna()).astype(int)
    g['del_days_above_5'] = g['_del_above'].rolling(5, min_periods=MIN_PERIODS_5).sum()
    g['vol_days_above_5'] = g['_vol_above'].rolling(5, min_periods=MIN_PERIODS_5).sum()

    g['pct_change_5d'] = ((g['close_price'] - g['close_price'].shift(5)) / g['close_price'].shift(5) * 100).round(2)

    day_range         = (g['high_price'] - g['low_price']).clip(lower=0.01)
    g['close_position'] = ((g['close_price'] - g['low_price']) / day_range).round(4)
    _is_buy_day       = g['close_position'] >= 0.5

    g['_del_pct']        = g['deliv_qty'] / g['ttl_trd_qty'].replace(0, pd.NA)
    g['_avg_del_pct_5']  = g['_del_pct'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['_avg_del_pct_30'] = g['_del_pct'].rolling(30, min_periods=MIN_PERIODS_30).mean()
    g['del_pct_ratio']   = (g['_avg_del_pct_5'] / g['_avg_del_pct_30'].replace(0, pd.NA)).round(4)

    g['_is_up_day'] = (g['close_price'] >= g['open_price']).astype(float)
    g['_up_vol']    = g['ttl_trd_qty'] * g['_is_up_day']
    g['_down_vol']  = g['ttl_trd_qty'] * (1 - g['_is_up_day'])
    _up_count_5     = g['_is_up_day'].rolling(5, min_periods=MIN_PERIODS_5).sum()
    _down_count_5   = (1 - g['_is_up_day']).rolling(5, min_periods=MIN_PERIODS_5).sum()
    _avg_up_vol_5   = g['_up_vol'].rolling(5,  min_periods=MIN_PERIODS_5).sum() / _up_count_5.clip(lower=1)
    _avg_down_vol_5 = g['_down_vol'].rolling(5, min_periods=MIN_PERIODS_5).sum() / _down_count_5.clip(lower=1)
    wyckoff         = (_down_count_5 == 0) | (_avg_up_vol_5 >= _avg_down_vol_5)

    g['_range_pct'] = (g['high_price'] - g['low_price']) / g['close_price'].replace(0, pd.NA)
    g['_atr_5']     = g['_range_pct'].rolling(5,  min_periods=MIN_PERIODS_5).mean()
    g['_atr_20']    = g['_range_pct'].rolling(20, min_periods=10).mean()
    g['atr_ratio']  = (g['_atr_5'] / g['_atr_20'].replace(0, pd.NA)).round(4)

    g['_sma_20']          = g['close_price'].rolling(20, min_periods=10).mean()
    g['sma_20_slope_pct'] = ((g['_sma_20'] - g['_sma_20'].shift(5)) / g['_sma_20'].shift(5) * 100).round(2)
    sma_ok = (~_is_buy_day | g['sma_20_slope_pct'].isna() | (g['sma_20_slope_pct'] >= SMA20_MIN_SLOPE))

    r = g.iloc[-1]
    ok = lambda v: 'PASS' if v else 'FAIL'
    print(f'\n=== {symbol} [{index_label}]  del_thresh={t["del"]}  vol_thresh={t["vol"]}')
    print(f'  C1  del_ratio        = {r.del_ratio:.3f}   {ok(r.del_ratio >= t["del"])}')
    print(f'  C2  vol_ratio        = {r.vol_ratio:.3f}   {ok(r.vol_ratio >= t["vol"])}')
    print(f'  C3  del_days_above_5 = {int(r.del_days_above_5)}       {ok(r.del_days_above_5 >= MIN_DAYS_ABOVE)}')
    print(f'  C4  vol_days_above_5 = {int(r.vol_days_above_5)}       {ok(r.vol_days_above_5 >= MIN_DAYS_ABOVE)}')
    print(f'  C5  pct_change_5d    = {r.pct_change_5d:.2f}%  {ok(abs(r.pct_change_5d) < CONSOLIDATION_PCT)}')
    print(f'  C6  del_pct_ratio    = {r.del_pct_ratio:.4f}  {ok(r.del_pct_ratio >= DEL_PCT_MIN_RATIO)}  (5d del%/30d del%)')
    print(f'  C7  wyckoff          =        {ok(wyckoff.iloc[-1])}  up_vol={_avg_up_vol_5.iloc[-1]:,.0f}  down_vol={_avg_down_vol_5.iloc[-1]:,.0f}')
    print(f'  C8  atr_ratio        = {r.atr_ratio:.4f}  {ok(r.atr_ratio < 1.0)}  (ATR5/ATR20, need <1)')
    print(f'  C9  sma_slope        = {r.sma_20_slope_pct:.2f}%  {ok(sma_ok.iloc[-1])}  is_buy={_is_buy_day.iloc[-1]}')
