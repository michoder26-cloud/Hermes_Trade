#!/usr/bin/env python3
"""
Reproduce the Mock AI 3-day backtest with the EXACT same parameters as the
DeepSeek R1 3-day run (Jun 1-3, 2026, sample_every_n=8, same config), so we can
dump Mock's per-trade history and compare trade-by-trade vs R1.

This mirrors llm_backtest_3day.py but with USE_MOCK_AI=true.
"""
from __future__ import annotations
import json
import os
import sys
import time
from pathlib import Path

PROJECT = Path("/home/tktf/Claw_Trade")
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))

# Neuter load_dotenv after the first call so our env values stick
from dotenv import load_dotenv as _orig  # noqa: E402
_orig()
import dotenv  # noqa: E402
dotenv.load_dotenv = lambda *a, **k: True

from config import Config, BacktestConfig  # noqa: E402

Config.POSITION_SIZE_PERCENT = 17.0
Config.MAX_LOT_SIZE = 999.0
Config.USE_TRAILING_STOP = True
Config.TRAIL_BREAKEVEN_TRIGGER = 1.0
Config.TRAIL_LOCK_TRIGGER = 2.0
Config.USE_FIXED_SL_TP = False

BacktestConfig.POSITION_SIZE_PERCENT = 17.0
BacktestConfig.MAX_LOT_SIZE = 0.85
BacktestConfig.USE_TRAILING_STOP = True
BacktestConfig.TRAIL_BREAKEVEN_TRIGGER = 1.0
BacktestConfig.TRAIL_LOCK_TRIGGER = 2.0
BacktestConfig.USE_FIXED_SL_TP = False

os.environ["USE_DCA"] = "false"
os.environ["DATA_SOURCE"] = "yfinance"
os.environ.setdefault("YFINANCE_INTERVAL", "1h")

INITIAL_BALANCE = 10000.0
SYMBOL = "GC=F"
START, END, SAMPLE = "2026-06-01", "2026-06-03", 8

os.environ["USE_MOCK_AI"] = "true"

from orchestrator import MasterOrchestrator  # noqa: E402

t0 = time.time()
orch = MasterOrchestrator(mode="BACKTEST")
os.environ["USE_MOCK_AI"] = "true"  # re-assert (constructor sets it true anyway)

orch.config.INITIAL_BALANCE = INITIAL_BALANCE
orch.backtester.current_balance = INITIAL_BALANCE
orch.backtester.initial_balance = INITIAL_BALANCE
orch.backtester.total_deposited = INITIAL_BALANCE
orch.backtester.equity_curve = [INITIAL_BALANCE]
orch.backtester.trades = []
orch.backtester.open_positions = []

orch.load_market_data(symbol=SYMBOL, start=START, end=END, interval="1h")
os.environ["USE_MOCK_AI"] = "true"

n_candles = len(orch.market_data)
print(f"[run] candles={n_candles} USE_MOCK_AI={os.environ.get('USE_MOCK_AI')}", flush=True)

orch.run_backtest(sample_every_n=SAMPLE)
elapsed = time.time() - t0

stats = orch.backtester.calculate_stats()
trades = [t.__dict__ for t in orch.backtester.trades]

out = {
    "label": "Mock AI (3-day, repro)",
    "start": START, "end": END, "sample_every_n": SAMPLE,
    "candles": n_candles,
    "total_trades": stats.total_trades,
    "winning_trades": stats.winning_trades,
    "losing_trades": stats.losing_trades,
    "win_rate_pct": round(stats.win_rate, 2),
    "net_profit": round(stats.net_profit, 2),
    "final_balance": round(orch.backtester.current_balance, 2),
    "elapsed_seconds": round(elapsed, 2),
}
print("\n=== MOCK 3-DAY REPRO RESULT ===")
print(json.dumps(out, indent=2))
print("\n=== MOCK TRADES ===")
for i, t in enumerate(trades, 1):
    print(f"Trade {i}: {t}")
    print()

OUT = PROJECT / "scratch"
with open(OUT / "mock3day_trades_repro.json", "w") as f:
    json.dump(trades, f, indent=2, default=str)
with open(OUT / "mock3day_result_repro.json", "w") as f:
    json.dump(out, f, indent=2, default=str)
print(f"[saved] {OUT/'mock3day_trades_repro.json'}")
