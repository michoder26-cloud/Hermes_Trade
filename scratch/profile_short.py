#!/usr/bin/env python3
"""Profile a short window to find the bottleneck."""
import sys, os, time, cProfile, pstats, io
from pathlib import Path
PROJECT_ROOT = Path("/home/tktf/Claw_Trade")
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))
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
# Take only first 2000 bars (~3 months) for profiling
short = h1.iloc[:500]
print(f"Profiling window: {len(short)} bars")

cfg = {
    "INITIAL_BALANCE": 10000.0, "POSITION_SIZE_PERCENT": 17.0,
    "RISK_REWARD_RATIO": 3.0, "ATR_PERIOD": 5, "ATR_SL_MULTIPLIER": 1.0,
    "MIN_SL_USD": 5.0, "MAX_DAILY_TRADES": 5, "MIN_CONFIDENCE": 0.40,  # LOW threshold to force trades
    "MAX_OPEN_POSITIONS": 3, "ESCALATING_CONFIDENCE": False, "ESCALATION_STEP": 0.03,
    "ANALYSIS_INTERVAL_BARS": 1, "ADAPTIVE_INTERVAL_WHEN_OPEN": False,
}

t0 = time.time()
pr = cProfile.Profile()
pr.enable()
sys_obj = SystemComparison(short, cfg)
res = sys_obj.run()
pr.disable()
elapsed = time.time() - t0
print(f"\n2000 bars took {elapsed:.2f}s -> projected full {len(h1)} bars: {elapsed * len(h1)/2000:.0f}s")
print(f"Trades: {res['total_trades']}")
print("\nTop 20 hot spots:")
s = io.StringIO()
ps = pstats.Stats(pr, stream=s).sort_stats("cumulative")
ps.print_stats(20)
print(s.getvalue())
