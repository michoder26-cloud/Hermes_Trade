#!/usr/bin/env python3
"""
GLM 5.2 backtest — 1-month window (June 1-30, 2026) via Ollama Cloud.

Derived from llm_backtest_3day.py. Runs GLM 5.2 (ollama-cloud provider)
over a full month to compare against Mock AI and DeepSeek R1 results.

Key correctness points (same as the R1 script):
  * mt5_connector.py calls load_dotenv(override=True) at import time, which
    clobbers USE_MOCK_AI / AI_PROVIDER. We neuter load_dotenv after the
    first call so our env values stick.
  * orchestrator.py line 28 sets USE_MOCK_AI=true in BACKTEST mode inside the
    constructor. Because every agent reads os.getenv("USE_MOCK_AI") live at
    call time, overriding the env var AFTER construction (before run_backtest)
    is sufficient — no monkey-patching of the agents needed.

Usage:
    python3 scratch/glm52_backtest_1month.py
    python3 scratch/glm52_backtest_1month.py --start 2026-06-01 --end 2026-06-30 --sample 8
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from pathlib import Path
from datetime import datetime

PROJECT = Path("/home/tktf/Claw_Trade")
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))

# Neuter load_dotenv BEFORE importing anything from src. We run it once to
# pull keys (incl. the real OLLAMA_CLOUD_API_KEY) from .env, then disable it.
from dotenv import load_dotenv as _orig_load_dotenv  # noqa: E402
_orig_load_dotenv()  # populate env from .env once
import dotenv  # noqa: E402
dotenv.load_dotenv = lambda *a, **k: True  # all future calls become no-ops

from config import Config, BacktestConfig  # noqa: E402

# Consistent configuration
Config.POSITION_SIZE_PERCENT = 17.0
Config.MAX_LOT_SIZE = 999.0
Config.USE_TRAILING_STOP = True
Config.TRAIL_BREAKEVEN_TRIGGER = 1.0
Config.TRAIL_LOCK_TRIGGER = 2.0
Config.USE_FIXED_SL_TP = False
Config.OPENROUTER_MODEL = "glm-5.2"  # Override for GLM 5.2

BacktestConfig.POSITION_SIZE_PERCENT = 17.0
BacktestConfig.MAX_LOT_SIZE = 0.85
BacktestConfig.USE_TRAILING_STOP = True
BacktestConfig.TRAIL_BREAKEVEN_TRIGGER = 1.0
BacktestConfig.TRAIL_LOCK_TRIGGER = 2.0
BacktestConfig.USE_FIXED_SL_TP = False
BacktestConfig.OPENROUTER_MODEL = "glm-5.2"  # Override for GLM 5.2

# Disable DCA so balance is directly comparable to mock results
os.environ["USE_DCA"] = "false"
os.environ["DATA_SOURCE"] = "yfinance"
os.environ.setdefault("YFINANCE_INTERVAL", "1h")

INITIAL_BALANCE = 10000.0
SYMBOL = "GC=F"

OUT_DIR = PROJECT / "scratch"
OUT_DIR.mkdir(exist_ok=True)

# GLM 5.2 pricing on Ollama Cloud (approx, USD per 1M tokens)
# GLM 5.2 is very cheap — ~$0.15/1M input, ~$0.60/1M output
GLM52_INPUT_PER_M = 0.15
GLM52_OUTPUT_PER_M = 0.60

MODEL = "glm-5.2"
PROVIDER = "ollama-cloud"


def ts_label():
    return datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")


def run_llm_backtest(start: str, end: str, sample_every_n: int) -> dict:
    print("\n" + "#" * 70)
    print(f"# GLM 5.2 backtest (Ollama Cloud) | {start} -> {end} | sample_every_n={sample_every_n}")
    print("#" * 70, flush=True)

    # Force LLM mode with Ollama Cloud provider
    os.environ["USE_MOCK_AI"] = "false"
    os.environ["AI_PROVIDER"] = PROVIDER
    os.environ["OLLAMA_CLOUD_MODEL"] = MODEL
    Config.AI_PROVIDER = PROVIDER
    Config.OLLAMA_CLOUD_MODEL = MODEL
    BacktestConfig.AI_PROVIDER = PROVIDER
    BacktestConfig.OLLAMA_CLOUD_MODEL = MODEL

    from orchestrator import MasterOrchestrator  # noqa: E402
    import ai_provider  # noqa: E402

    # Pre-flight: ensure the API key resolves from env
    api_key = os.getenv("OLLAMA_CLOUD_API_KEY", "")
    if not api_key or api_key in ("***", ""):
        raise RuntimeError("OLLAMA_CLOUD_API_KEY not set / is placeholder. Aborting.")
    print(f"[preflight] OLLAMA_CLOUD_API_KEY len={len(api_key)} prefix={api_key[:10]}...",
          flush=True)
    print(f"[preflight] AI_PROVIDER={os.getenv('AI_PROVIDER')}", flush=True)
    print(f"[preflight] OLLAMA_CLOUD_MODEL={os.getenv('OLLAMA_CLOUD_MODEL')}", flush=True)

    # Count API calls (via wrapper) and capture token usage (via requests.post
    # interception). We intercept the HTTP layer inside ai_provider to grab
    # data["usage"] from the raw JSON response.
    stats = {"calls": 0, "errors": 0,
             "prompt_tokens": 0, "completion_tokens": 0,
             "total_tokens": 0}

    _orig_call = getattr(ai_provider, "call_ai_api", None)
    if _orig_call is None:
        raise RuntimeError("Cannot find call_ai_api in ai_provider")
    if not getattr(_orig_call, "_wrapped", False):
        def _wrapped(*a, **k):
            stats["calls"] += 1
            try:
                resp = _orig_call(*a, **k)
            except Exception:
                stats["errors"] += 1
                raise
            return resp
        _wrapped._wrapped = True  # type: ignore[attr-defined]
        ai_provider.call_ai_api = _wrapped

    # Intercept requests.post inside ai_provider to harvest token usage from the
    # raw JSON body (Ollama Cloud includes a top-level "usage" object).
    _ap_requests = ai_provider.requests
    _orig_post = _ap_requests.post
    if not getattr(_orig_post, "_wrapped", False):
        def _post_wrapped(url, *a, **k):
            resp = _orig_post(url, *a, **k)
            try:
                if "ollama.com" in str(url) and resp.status_code == 200:
                    data = resp.json()
                    u = data.get("usage") or {}
                    stats["prompt_tokens"] += int(u.get("prompt_tokens", 0) or 0)
                    stats["completion_tokens"] += int(u.get("completion_tokens", 0) or 0)
                    stats["total_tokens"] += int(u.get("total_tokens", 0) or 0)
            except Exception:
                pass
            return resp
        _post_wrapped._wrapped = True  # type: ignore[attr-defined]
        _ap_requests.post = _post_wrapped

    t0 = time.time()

    # CRITICAL: Agents read Config.OPENROUTER_MODEL in their __init__ and pass
    # it as the model parameter to call_ai_api. Since _call_ollama_cloud uses
    # the passed model (non-None) instead of the OLLAMA_CLOUD_MODEL env var,
    # we must override OPENROUTER_MODEL to the correct GLM 5.2 model name.
    Config.OPENROUTER_MODEL = "glm-5.2"
    BacktestConfig.OPENROUTER_MODEL = "glm-5.2"

    # Construct orchestrator (this sets USE_MOCK_AI=true in BACKTEST mode)
    orch = MasterOrchestrator(mode="BACKTEST")
    # Override the constructor's hard-coded USE_MOCK_AI=true (agents read it live)
    os.environ["USE_MOCK_AI"] = "false"
    os.environ["AI_PROVIDER"] = PROVIDER
    os.environ["OLLAMA_CLOUD_MODEL"] = MODEL

    orch.config.INITIAL_BALANCE = INITIAL_BALANCE
    orch.backtester.current_balance = INITIAL_BALANCE
    orch.backtester.initial_balance = INITIAL_BALANCE
    orch.backtester.total_deposited = INITIAL_BALANCE
    orch.backtester.equity_curve = [INITIAL_BALANCE]
    orch.backtester.trades = []
    orch.backtester.open_positions = []

    orch.load_market_data(symbol=SYMBOL, start=start, end=end, interval="1h")
    # Re-assert env in case load_market_data re-imported anything that ran dotenv
    os.environ["USE_MOCK_AI"] = "false"
    os.environ["AI_PROVIDER"] = PROVIDER
    os.environ["OLLAMA_CLOUD_MODEL"] = MODEL

    n_candles = len(orch.market_data)
    n_analyses = (n_candles + sample_every_n - 1) // sample_every_n
    print(f"[run] candles={n_candles}  analyses~={n_analyses}  "
          f"USE_MOCK_AI={os.environ.get('USE_MOCK_AI')}  "
          f"PROVIDER={os.environ.get('AI_PROVIDER')}  "
          f"MODEL={os.environ.get('OLLAMA_CLOUD_MODEL')}", flush=True)

    orch.run_backtest(sample_every_n=sample_every_n)
    elapsed = time.time() - t0

    bk = orch.backtester.calculate_stats()
    cost_in = (stats["prompt_tokens"] / 1_000_000.0) * GLM52_INPUT_PER_M
    cost_out = (stats["completion_tokens"] / 1_000_000.0) * GLM52_OUTPUT_PER_M
    cost_est = cost_in + cost_out

    result = {
        "label": "GLM 5.2 (1-month, Ollama Cloud)",
        "start": start,
        "end": end,
        "model": MODEL,
        "provider": PROVIDER,
        "sample_every_n": sample_every_n,
        "candles": n_candles,
        "estimated_analyses": n_analyses,
        "total_trades": bk.total_trades,
        "winning_trades": bk.winning_trades,
        "losing_trades": bk.losing_trades,
        "win_rate_pct": round(bk.win_rate, 2),
        "net_profit": round(bk.net_profit, 2),
        "return_pct": round(bk.return_pct, 2),
        "gross_profit": round(bk.gross_profit, 2),
        "gross_loss": round(bk.gross_loss, 2),
        "profit_factor": (None if bk.profit_factor == float("inf")
                          else round(bk.profit_factor, 2)),
        "max_drawdown_pct": round(bk.max_drawdown_pct, 2),
        "avg_profit_per_trade": round(bk.avg_profit_per_trade, 2),
        "sharpe_ratio": round(bk.sharpe_ratio, 2),
        "final_balance": round(orch.backtester.current_balance, 2),
        "elapsed_seconds": round(elapsed, 1),
        "api_calls": stats["calls"],
        "api_errors": stats["errors"],
        "prompt_tokens": stats["prompt_tokens"],
        "completion_tokens": stats["completion_tokens"],
        "total_tokens": stats["total_tokens"],
        "cost_estimate_usd": round(cost_est, 4),
    }
    print(f"[done] {elapsed:.1f}s | trades={bk.total_trades} WR={bk.win_rate:.1f}% "
          f"P&L=${bk.net_profit:.2f} | api_calls={stats['calls']} "
          f"errors={stats['errors']} tokens={stats['total_tokens']} "
          f"~${cost_est:.4f}", flush=True)

    # Save trade history
    hist_path = OUT_DIR / f"glm52_1month_trades_{ts_label()}.json"
    try:
        with open(hist_path, "w", encoding="utf-8") as f:
            json.dump([t.__dict__ for t in orch.backtester.trades],
                      f, indent=2, default=str)
        result["trade_history_file"] = str(hist_path)
    except Exception as e:
        result["trade_history_file"] = f"error: {e}"

    # Persist result JSON
    out_path = OUT_DIR / f"glm52_1month_result_{ts_label()}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)
    print(f"[saved] {out_path}", flush=True)

    del orch
    gc.collect()
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-06-01")
    ap.add_argument("--end", default="2026-06-30")
    ap.add_argument("--sample", type=int, default=8,
                    help="sample_every_n (candles). 8 => every 4h on 1h data")
    args = ap.parse_args()

    res = run_llm_backtest(args.start, args.end, args.sample)
    print("\n" + "=" * 70)
    print("GLM 5.2 1-MONTH BACKTEST RESULT (Ollama Cloud)")
    print("=" * 70)
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
