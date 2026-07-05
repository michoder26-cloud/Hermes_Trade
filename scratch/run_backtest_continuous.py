import os
import sys
from pathlib import Path
import json
import pandas as pd
from datetime import datetime

project_root = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "src"))

from orchestrator import MasterOrchestrator
from config import Config, BacktestConfig


def main():
    # Force mock mode and yfinance locally
    os.environ["USE_MOCK_AI"] = "true"
    os.environ["DATA_SOURCE"] = "yfinance"
    os.environ["USE_DCA"] = "false"

    # Force override Config and BacktestConfig attributes directly in python to bypass caching!
    Config.POSITION_SIZE_PERCENT = 1.5  # 1.5% safe risk
    Config.USE_TRAILING_STOP = True
    Config.TRAIL_BREAKEVEN_TRIGGER = 1.0
    Config.TRAIL_LOCK_TRIGGER = 2.0
    Config.USE_FIXED_SL_TP = False

    BacktestConfig.POSITION_SIZE_PERCENT = 1.5
    BacktestConfig.USE_TRAILING_STOP = True
    BacktestConfig.TRAIL_BREAKEVEN_TRIGGER = 1.0
    BacktestConfig.TRAIL_LOCK_TRIGGER = 2.0
    BacktestConfig.USE_FIXED_SL_TP = False

    # Initialize one orchestrator for the entire run so memory carries over
    orch = MasterOrchestrator(mode="BACKTEST")
    orch.config.INITIAL_BALANCE = 10000.0

    # Generate months from 2024-06-01 to 2026-05-31 (24 months)
    start_date = datetime(2024, 6, 1)
    end_date = datetime(2026, 5, 31)
    months = []
    i = 0
    while True:
        current_month = start_date + pd.DateOffset(months=i)
        next_month = start_date + pd.DateOffset(months=i + 1)
        if current_month > datetime(2026, 5, 1):
            break
        months.append((
            current_month.strftime("%Y-%m"),
            current_month.strftime("%Y-%m-%d"),
            next_month.strftime("%Y-%m-%d")
        ))
        i += 1

    monthly_reports = []
    starting_balance = 10000.0

    print("=" * 60)
    print("Claw Trade — Continuous Backtest (Aug 2024 – Dec 2025)")
    print(f"Config: Position Size = 1.5%, Trailing Stop = ON")
    print(f"Total Months: {len(months)} | Starting Balance: ${starting_balance:,.2f}")
    print("=" * 60)

    for name, start, end in months:
        print("\n" + "-" * 60)
        print(f"  Month: {name} | Account Balance: ${orch.backtester.current_balance:,.2f}")
        print("-" * 60)

        try:
            orch.load_market_data(
                symbol="GC=F",
                start=start,
                end=end,
                interval="1h"
            )

            if orch.market_data.empty:
                print(f"  ⚠ Warning: No market data for {name}, skipping.")
                continue

            # Reset trades for the month, but keep the current balance and learning_memory!
            orch.backtester.trades = []

            # Run backtest
            orch.run_backtest(sample_every_n=1)
            stats = orch.backtester.calculate_stats()

            monthly_reports.append({
                "month": name,
                "start_date": start,
                "end_date": end,
                "balance_before": round(orch.backtester.current_balance - stats.net_profit, 2),
                "net_profit": round(stats.net_profit, 2),
                "return_pct": round(stats.return_pct, 2),
                "total_trades": stats.total_trades,
                "win_rate": round(stats.win_rate, 2),
                "winning_trades": stats.winning_trades,
                "losing_trades": stats.losing_trades,
                "max_drawdown_pct": round(stats.max_drawdown_pct, 2),
            })

            print(f"  ✅ Finished {name}: P&L = ${stats.net_profit:,.2f} ({stats.return_pct:.2f}%) | "
                  f"Trades = {stats.total_trades} | WR = {stats.win_rate:.1f}% | "
                  f"DD = {stats.max_drawdown_pct:.2f}%")

            # Run optimization cycle at end of each month
            try:
                orch._run_optimization_cycle()
            except Exception as opt_e:
                print(f"  ⚠ Optimization cycle warning: {opt_e}")

        except Exception as e:
            print(f"  ❌ Error running month {name}: {e}")

    # --- Summary ---
    final_balance = orch.backtester.current_balance
    total_pnl = final_balance - starting_balance
    total_return_pct = (total_pnl / starting_balance) * 100

    print("\n" + "=" * 60)
    print("  MONTHLY BREAKDOWN")
    print("=" * 60)
    print(f"{'Month':<10} {'Balance':>10} {'P&L $':>10} {'Return%':>8} {'Trades':>7} {'WinRate':>7} {'MaxDD%':>7}")
    print("-" * 60)
    for r in monthly_reports:
        print(f"{r['month']:<10} {r['balance_before']:>10.2f} {r['net_profit']:>10.2f} "
              f"{r['return_pct']:>7.2f}% {r['total_trades']:>7} {r['win_rate']:>6.1f}% "
              f"{r['max_drawdown_pct']:>6.2f}%")
    print("-" * 60)
    print(f"{'TOTAL':<10} {'':>10} {total_pnl:>10.2f} {total_return_pct:>7.2f}%")
    print("=" * 60)

    # Save final report to JSON
    report_file = project_root / "scratch" / "backtest_continuous_results.json"
    output = {
        "config": {
            "symbol": "GC=F",
            "interval": "1h",
            "position_size_percent": 1.5,
            "use_trailing_stop": True,
            "trail_breakeven_trigger": 1.0,
            "trail_lock_trigger": 2.0,
            "use_fixed_sl_tp": False,
            "initial_balance": starting_balance,
        },
        "period": {
            "start": "2024-08-01",
            "end": "2025-12-31",
            "total_months": len(months),
        },
        "monthly_reports": monthly_reports,
        "summary": {
            "final_balance": round(final_balance, 2),
            "total_net_profit": round(total_pnl, 2),
            "total_return_pct": round(total_return_pct, 2),
            "total_trades": sum(r["total_trades"] for r in monthly_reports),
            "avg_monthly_return_pct": round(
                sum(r["return_pct"] for r in monthly_reports) / len(monthly_reports), 2
            ) if monthly_reports else 0,
            "learning_memory_size": len(orch.learning_memory),
        },
        "learning_memory": orch.learning_memory,
    }
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\n  📁 Results saved to: {report_file}")
    print(f"  💰 Final Account Balance: ${final_balance:,.2f}")
    print(f"  📈 Total Net P&L: ${total_pnl:,.2f}")
    print(f"  📊 Total Return: {total_return_pct:.2f}%")
    print(f"  🧠 Lessons Learned in Memory: {len(orch.learning_memory)}")
    print("=" * 60)


if __name__ == "__main__":
    main()
