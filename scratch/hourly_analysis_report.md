# Claw Trade — Hourly Performance Analysis (UTC)

## Summary of What Was Done

Analyzed all available trade data sources in `/home/tktf/Claw_Trade/` to produce hourly (UTC) performance breakdowns:

1. **`trades_detail.json`** — Main backtest (2025, 18 trades)
2. **`trade_memory.db`** — SQLite database (all-time trades)
3. **`scratch/llm3day_trades_20260705T214534Z.json`** — DeepSeek R1 (3-day, June 2026, 9 trades)
4. **`scratch/glm52_1month_trades_20260705T182247Z.json`** — GLM 5.2 (1-month, June 2026, 9 trades)
5. **`scratch/24month_training_results.json`** — Learning memory (99 trades, Sep 2024–May 2026)
6. **`scratch/compare_old_vs_new.py`** — Old Golden Hours filter definition

Created analysis script at: `/home/tktf/Claw_Trade/scratch/hourly_analysis.py`

---

## Key Findings

### 1. Golden Hours Filter — What Was Excluded

The **old** Golden Hours filter (in `scratch/compare_old_vs_new.py` line 129-130):
```python
def is_golden_hour(hour: int) -> bool:
    return 1 <= hour <= 22
```
This **excluded hours 23:00 and 00:00 UTC** — the Asian session open.

The **current** `is_golden_hour()` in `src/orchestrator.py` (line 367-369) returns `True` always — 24/7 trading, no restrictions.

### 2. Asian Session (23:00-00:59 UTC) — Actually PROFITABLE

| Source | Hour 23 UTC | Hour 00 UTC |
|--------|------------|------------|
| **DeepSeek R1 3-day** | 2 trades, **+$43,836** (100% WR) | No trades |
| **GLM 5.2 1-month** | 2 trades, **+$9,162** (100% WR) | No trades |
| **Main Backtest (2025)** | No trades (filtered out) | No trades (filtered out) |
| **Learning Memory (24mo)** | 2 trades | 4 trades |

**Conclusion: Hour 23 UTC was the 2nd most profitable hour in the DeepSeek R1 backtest (+$43,836) and the most profitable in the GLM 5.2 backtest (+$9,162). The old Golden Hours filter was incorrectly excluding a highly profitable session.**

### 3. Most Active Trading Hours (Learning Memory, 99 trades)

| Hour UTC | Trades | Session |
|----------|--------|---------|
| **02:00** | **26** | Asian (Tokyo open) |
| **01:00** | **18** | Asian |
| **05:00** | **14** | Tokyo-London overlap |
| **06:00** | **14** | Tokyo-London overlap |
| **09:00** | **14** | London open |
| **11:00** | **12** | London |
| **10:00** | **10** | London |
| **00:00** | **4** | Asian (excluded by old GH) |
| **23:00** | **2** | Asian (excluded by old GH) |

Hours **01:00-02:00 UTC** are the most active — these are Asian session hours that were **NOT** excluded by the old Golden Hours filter (only 23:00 and 00:00 were excluded).

### 4. Profitable vs Loss-Making Hours

**Most Profitable (DeepSeek R1):**
| Hour UTC | PnL | Win Rate |
|----------|-----|----------|
| 09:00 | +$46,371 | 100% (2/2) |
| 23:00 | +$43,836 | 100% (2/2) |
| 15:00 | +$20,537 | 100% (1/1) |
| 22:00 | +$10,854 | 100% (1/1) |
| 13:00 | +$7,181 | 100% (1/1) |

**Loss-Making (GLM 5.2):**
| Hour UTC | PnL | Win Rate |
|----------|-----|----------|
| 01:00 | -$2,818 | 0% (0/1) |
| 19:00 | -$2,336 | 0% (0/1) |
| 09:00 | -$1,698 | 0% (0/1) |
| 14:00 | -$1,467 | 0% (0/1) |

### 5. Main Backtest (2025) — All Hours Were Loss-Making

The 2025 backtest (18 trades) was **net negative across all hours**:
- **Total PnL: -$1,028** across 18 trades
- Only 2 profitable hours: Hour 14 (+$528) and Hour 05 (+$366)
- Worst hours: Hour 16 (-$383), Hour 06 (-$364), Hour 13 (-$196)
- **No Asian session trades at all** (hours 23, 00 were filtered out)

### 6. Regarding User's Memory of "Heavy Losses" in Asian Session

The user's recollection of Asian session losses likely comes from:
- **March-April 2025** — The worst period overall (March: 0W/4L, April: 2W/5L, -$985 net)
- **Hours 01-02 UTC** — These are Asian session hours that were active and had mixed results. The learning memory shows 44 trades at hours 01-02 combined, making them the most active but not necessarily the worst performing
- The **old Golden Hours filter** excluded hours 23-00, so any losses there were from the M15 fallback trades, not the main H1 strategy

---

## Files Created

- `/home/tktf/Claw_Trade/scratch/hourly_analysis.py` — Reusable hourly analysis script

## Issues Encountered

- The SQLite DB (`trade_memory.db`) only has 2 trades with PnL data — insufficient for analysis
- The main backtest (`trades_detail.json`) has no Asian session trades because the old Golden Hours filter excluded them
- Timestamp formats vary across files (ISO, with/without timezone, different separators) — the parser handles all formats found
