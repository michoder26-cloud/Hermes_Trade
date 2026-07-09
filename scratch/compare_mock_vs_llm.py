#!/usr/bin/env python3
"""
Mock AI vs DeepSeek R1 comparison backtest.
Runs three scenarios and writes a comparison JSON.

Scenarios:
  1. Mock AI  - 1 month (2026-06-01 .. 2026-06-30)  [fast, free]
  2. Mock AI  - 1 week  (2026-06-01 .. 2026-06-07)  [fast, free]
  3. DeepSeek R1 (real LLM) - 1 week (2026-06-01 .. 2026-06-07)

For LLM run, the env override happens AFTER MasterOrchestrator init so that
its `os.environ["USE_MOCK_AI"] = "true"` (line 28 in orchestrator.py) is
overridden. We then rebuild the agent instances by setting USE_MOCK_AI=false
before they are constructed (we instantiate orchestrator with mock, then
flip env and re-create agents via attribute re-assignment) — simplest
approach: patch env BEFORE constructing orchestrator and monkey-patch the
hard-coded line by re-setting env right after construction.
"""
from __future__ import annotations

import os
import sys
import json
import time
import gc
from pathlib import Path
from datetime import datetime

PROJECT = Path("/home/tktf/Claw_Trade")
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))

# IMPORTANT: mt5_connector.py calls load_dotenv(override=True) at module level.
# That re-reads .env and clobbers any USE_MOCK_AI / OPENROUTER_MODEL we set in
# os.environ. We neuter load_dotenv BEFORE importing anything from src so our
# env values stick. (config.py also calls load_dotenv — we want its first call
# to populate keys from .env, but subsequent calls to be no-ops. We do this by
# running load_dotenv once here, then patching it.)
from dotenv import load_dotenv as _orig_load_dotenv  # noqa: E402
_orig_load_dotenv()  # populate env from .env once
import dotenv  # noqa: E402
dotenv.load_dotenv = lambda *a, **k: True  # neuter all future calls

# Must import config/orchestrator AFTER neutering dotenv
from config import Config, BacktestConfig  # noqa: E402

# -------------------------------------------------------------------
# Common configuration — keep consistent across all scenarios
# -------------------------------------------------------------------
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

# Disable monthly DCA deposits so balances are directly comparable
os.environ["USE_DCA"] = "false"
os.environ["DATA_SOURCE"] = "yfinance"
os.environ.setdefault("YFINANCE_INTERVAL", "1h")

INITIAL_BALANCE = 10000.0
SYMBOL = "GC=F"
SAMPLE_EVERY_N = 24  # analysis every 24 candles (same as 24-month script)

OUT_DIR = PROJECT / "scratch"
OUT_DIR.mkdir(exist_ok=True)


def scenario_label():
    return datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")


def run_scenario(label: str, start: str, end: str, use_llm: bool,
                 model: str | None = None,
                 sample_every_n: int = SAMPLE_EVERY_N) -> dict:
    """Run one backtest scenario and return a stats dict."""
    print("\n" + "#" * 70)
    print(f"# SCENARIO: {label}")
    print(f"# Period: {start} -> {end} | LLM: {use_llm} | Model: {model}")
    print("#" * 70, flush=True)

    # Reset env for this scenario
    os.environ["USE_MOCK_AI"] = "false" if use_llm else "true"
    if model:
        os.environ["OPENROUTER_MODEL"] = model
        Config.OPENROUTER_MODEL = model
        BacktestConfig.OPENROUTER_MODEL = model

    # Import orchestrator (re-import to pick up env if needed)
    from orchestrator import MasterOrchestrator
    import ai_provider

    # API call counter — wrap the OpenRouter caller so we can measure real cost.
    api_call_count = {"n": 0, "errors": 0}
    _orig_call = getattr(ai_provider, "call_openrouter_api", None)
    if _orig_call is not None and not getattr(_orig_call, "_wrapped", False):
        def _wrapped_call(*a, **k):
            api_call_count["n"] += 1
            try:
                return _orig_call(*a, **k)
            except Exception:
                api_call_count["errors"] += 1
                raise
        _wrapped_call._wrapped = True
        ai_provider.call_openrouter_api = _wrapped_call
        # Also patch agents module reference (agents imports call_openrouter_api)
        import agents as _agents_mod
        if hasattr(_agents_mod, "call_openrouter_api"):
            _agents_mod.call_openrouter_api = _wrapped_call

    t0 = time.time()
    orch = MasterOrchestrator(mode="BACKTEST")

    # Override the hard-coded USE_MOCK_AI=true that the constructor sets
    # in BACKTEST mode (orchestrator.py line 28).
    os.environ["USE_MOCK_AI"] = "false" if use_llm else "true"

    orch.config.INITIAL_BALANCE = INITIAL_BALANCE
    orch.backtester.current_balance = INITIAL_BALANCE
    orch.backtester.initial_balance = INITIAL_BALANCE
    orch.backtester.total_deposited = INITIAL_BALANCE
    orch.backtester.equity_curve = [INITIAL_BALANCE]
    orch.backtester.trades = []
    orch.backtester.open_positions = []

    # Load market data
    orch.load_market_data(symbol=SYMBOL, start=start, end=end, interval="1h")
    # Defensive: re-assert env in case any import path re-ran dotenv.
    os.environ["USE_MOCK_AI"] = "false" if use_llm else "true"
    if model:
        os.environ["OPENROUTER_MODEL"] = model
    n_candles = len(orch.market_data)
    n_analyses = (n_candles + sample_every_n - 1) // sample_every_n
    print(f"[{label}] candles={n_candles}  analyses~={n_analyses}  "
          f"sample_every_n={sample_every_n}  "
          f"USE_MOCK_AI={os.environ.get('USE_MOCK_AI')}", flush=True)

    # Run
    orch.run_backtest(sample_every_n=sample_every_n)
    elapsed = time.time() - t0

    stats = orch.backtester.calculate_stats()
    result = {
        "label": label,
        "start": start,
        "end": end,
        "use_llm": use_llm,
        "model": model,
        "candles": n_candles,
        "estimated_analyses": n_analyses,
        "total_trades": stats.total_trades,
        "winning_trades": stats.winning_trades,
        "losing_trades": stats.losing_trades,
        "win_rate_pct": round(stats.win_rate, 2),
        "net_profit": round(stats.net_profit, 2),
        "return_pct": round(stats.return_pct, 2),
        "gross_profit": round(stats.gross_profit, 2),
        "gross_loss": round(stats.gross_loss, 2),
        "profit_factor": (None if stats.profit_factor == float("inf")
                          else round(stats.profit_factor, 2)),
        "max_drawdown_pct": round(stats.max_drawdown_pct, 2),
        "avg_profit_per_trade": round(stats.avg_profit_per_trade, 2),
        "sharpe_ratio": round(stats.sharpe_ratio, 2),
        "final_balance": round(orch.backtester.current_balance, 2),
        "elapsed_seconds": round(elapsed, 1),
        "api_calls": api_call_count["n"],
        "api_errors": api_call_count["errors"],
    }
    print(f"[{label}] DONE in {elapsed:.1f}s | trades={stats.total_trades} "
          f"WR={stats.win_rate:.1f}% P&L=${stats.net_profit:.2f}", flush=True)

    # Save per-scenario trade history
    if use_llm:
        hist_path = OUT_DIR / f"compare_trades_llm_{scenario_label()}.json"
    else:
        hist_path = OUT_DIR / f"compare_trades_mock_{label.replace(' ', '_')}_{scenario_label()}.json"
    try:
        with open(hist_path, "w", encoding="utf-8") as f:
            json.dump([t.__dict__ for t in orch.backtester.trades],
                      f, indent=2, default=str)
        result["trade_history_file"] = str(hist_path)
    except Exception as e:
        result["trade_history_file"] = f"error: {e}"

    # Cleanup
    del orch
    gc.collect()
    return result


def main():
    results = {}

    # ---- Scenario 1: Mock AI, 1 month (June 2026) ----
    results["mock_1month"] = run_scenario(
        label="Mock AI (1 month)",
        start="2026-06-01", end="2026-06-30",
        use_llm=False,
    )

    # ---- Scenario 2: Mock AI, 1 week (June 1-7, 2026) ----
    # Denser sampling (every 8 candles = every 4h on 1h data) so the 1-week
    # window has enough analysis rounds to generate comparable trades.
    results["mock_1week"] = run_scenario(
        label="Mock AI (1 week)",
        start="2026-06-01", end="2026-06-07",
        use_llm=False,
        sample_every_n=8,
    )

    # ---- Scenario 3: DeepSeek R1, 1 week (June 1-7, 2026) ----
    # Same denser sampling so the LLM gets a fair shot at the same windows.
    results["llm_1week"] = run_scenario(
        label="DeepSeek R1 (1 week)",
        start="2026-06-01", end="2026-06-07",
        use_llm=True,
        model="deepseek/deepseek-r1",
        sample_every_n=8,
    )

    # Persist combined results
    out_path = OUT_DIR / f"compare_mock_vs_deepseek_{scenario_label()}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, default=str)

    print("\n" + "=" * 70)
    print("COMPARISON SUMMARY")
    print("=" * 70)
    print(json.dumps(results, indent=2, default=str))
    print(f"\nSaved -> {out_path}")


if __name__ == "__main__":
    main()
