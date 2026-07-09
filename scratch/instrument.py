#!/usr/bin/env python3
"""Instrumented run: print per-bar timing when trade activity happens."""
import sys, os, time
from pathlib import Path
PROJECT_ROOT = Path("/home/tktf/Claw_Trade")
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "scratch"))
os.environ["USE_MOCK_AI"] = "true"
os.environ["USE_TRAILING_STOP"] = "true"
os.environ["TRAIL_BREAKEVEN_TRIGGER"] = "1.0"
os.environ["TRAIL_LOCK_TRIGGER"] = "2.0"
os.environ["TRAIL_STEP"] = "10.0"
os.environ["USE_ATR_SL"] = "true"
os.environ["USE_DCA"] = "false"
import logging
logging.basicConfig(level=logging.WARNING)

from compare_old_vs_new import load_h1_data, SystemComparison

h1 = load_h1_data()
short = h1.iloc[:1350]
print(f"Bars: {len(short)}", flush=True)

cfg = {
    "INITIAL_BALANCE": 10000.0, "POSITION_SIZE_PERCENT": 17.0,
    "RISK_REWARD_RATIO": 3.0, "ATR_PERIOD": 5, "ATR_SL_MULTIPLIER": 1.0,
    "MIN_SL_USD": 5.0, "MAX_DAILY_TRADES": 5, "MIN_CONFIDENCE": 0.40,
    "MAX_OPEN_POSITIONS": 3, "ESCALATING_CONFIDENCE": False, "ESCALATION_STEP": 0.03,
    "ANALYSIS_INTERVAL_BARS": 1, "ADAPTIVE_INTERVAL_WHEN_OPEN": False,
}

sys_obj = SystemComparison(short, cfg)
# Monkey-patch run to instrument
n = sys_obj._n
base_interval = cfg["ANALYSIS_INTERVAL_BARS"]
last_analysis_idx = -999
t_start = time.time()
slow_count = 0
for idx in range(n):
    ts = sys_obj._index[idx]
    t_pre = time.time()
    if sys_obj.bt.open_positions:
        sys_obj.bt.check_stop_levels(str(ts), sys_obj._close[idx], sys_obj._high[idx], sys_obj._low[idx])
    if idx - last_analysis_idx >= base_interval:
        sys_obj.analyze_at(idx)
        last_analysis_idx = idx
    bar_el = time.time() - t_pre
    # Print AFTER processing, for bars >= 1200 OR slow bars
    if idx >= 1258 or bar_el > 0.05:
        print(f"  bar {idx:5d}  {bar_el:.4f}s  open={len(sys_obj.bt.open_positions)}  trades={len(sys_obj.bt.trades)}  close={sys_obj._close[idx]:.2f}", flush=True)
        if bar_el > 5:
            print("  -> STUCK on this bar, aborting", flush=True)
            break
total = time.time() - t_start
print(f"Total: {total:.2f}s, processed {idx+1} bars", flush=True)
