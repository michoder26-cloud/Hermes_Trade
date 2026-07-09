#!/usr/bin/env python3
"""Quick sanity: count trades with threshold 0.40 over 2000 bars, time it."""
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
print(f"Total H1 bars: {len(h1)}")

for n in [500, 1000, 1500]:
    short = h1.iloc[:n]
    cfg = {
        "INITIAL_BALANCE": 10000.0, "POSITION_SIZE_PERCENT": 17.0,
        "RISK_REWARD_RATIO": 3.0, "ATR_PERIOD": 5, "ATR_SL_MULTIPLIER": 1.0,
        "MIN_SL_USD": 5.0, "MAX_DAILY_TRADES": 5, "MIN_CONFIDENCE": 0.40,
        "MAX_OPEN_POSITIONS": 3, "ESCALATING_CONFIDENCE": False, "ESCALATION_STEP": 0.03,
        "ANALYSIS_INTERVAL_BARS": 1, "ADAPTIVE_INTERVAL_WHEN_OPEN": False,
    }
    t0 = time.time()
    sys_obj = SystemComparison(short, cfg)
    res = sys_obj.run()
    el = time.time() - t0
    print(f"  n={n:5d}  time={el:6.2f}s  trades={res['total_trades']:3d}  final=${res['final_balance']:,.2f}")

# Now try with real threshold 0.78 to see trade frequency
print("\n--- Real threshold 0.78 ---")
for n in [500, 1000, 2000]:
    short = h1.iloc[:n]
    cfg = {
        "INITIAL_BALANCE": 10000.0, "POSITION_SIZE_PERCENT": 17.0,
        "RISK_REWARD_RATIO": 3.0, "ATR_PERIOD": 5, "ATR_SL_MULTIPLIER": 1.0,
        "MIN_SL_USD": 5.0, "MAX_DAILY_TRADES": 5, "MIN_CONFIDENCE": 0.78,
        "MAX_OPEN_POSITIONS": 3, "ESCALATING_CONFIDENCE": False, "ESCALATION_STEP": 0.03,
        "ANALYSIS_INTERVAL_BARS": 1, "ADAPTIVE_INTERVAL_WHEN_OPEN": False,
    }
    t0 = time.time()
    sys_obj = SystemComparison(short, cfg)
    res = sys_obj.run()
    el = time.time() - t0
    print(f"  n={n:5d}  time={el:6.2f}s  trades={res['total_trades']:3d}  final=${res['final_balance']:,.2f}")
