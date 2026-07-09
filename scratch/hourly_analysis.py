#!/usr/bin/env python3
"""Analyze Claw Trade performance by hour of day (UTC)."""
import json, os
from collections import defaultdict
from datetime import datetime

PROJECT = "/home/tktf/Claw_Trade"

def parse_hour_utc(entry_time_str):
    """Extract UTC hour from various timestamp formats."""
    s = entry_time_str.strip()
    # Try ISO format with timezone
    for fmt in ["%Y-%m-%d %H:%M:%S%z", "%Y-%m-%dT%H:%M:%S%z", 
                "%Y-%m-%d %H:%M:%S+00:00", "%Y-%m-%dT%H:%M:%S+00:00",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]:
        try:
            dt = datetime.strptime(s.replace(" ", "T") if "T" not in s else s, fmt)
            # If it has timezone info, convert to UTC
            if dt.tzinfo:
                dt = dt.astimezone(datetime.utcnow().astimezone().tzinfo)
                # Get UTC offset
                utc_offset = dt.utcoffset()
                if utc_offset:
                    dt = (dt - utc_offset).replace(tzinfo=None)
            return dt.hour
        except:
            pass
    # Try parsing with timezone offset like -04:00
    try:
        if "-04:00" in s or "-05:00" in s or "+00:00" in s:
            # Extract offset
            parts = s.split(" ")
            time_part = parts[0] + "T" + parts[1] if "T" not in s else s
            # Simple: just take the hour from the time part
            for sep in [" ", "T"]:
                if sep in s:
                    time_str = s.split(sep)[1] if sep == " " else s.split(sep)[1]
                    hour = int(time_str.split(":")[0])
                    return hour
    except:
        pass
    return None

def analyze_trades_file(filepath, label):
    """Analyze trades from a JSON file and return hourly stats."""
    if not os.path.exists(filepath):
        print(f"  [SKIP] {filepath} not found")
        return None
    
    with open(filepath) as f:
        try:
            trades = json.load(f)
        except:
            print(f"  [ERROR] Could not parse {filepath}")
            return None
    
    if not isinstance(trades, list):
        trades = [trades]
    
    hourly = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "total_pnl": 0.0, "pnls": []})
    
    for t in trades:
        entry = t.get("entry_time", t.get("timestamp", ""))
        if not entry:
            continue
        
        hour = parse_hour_utc(str(entry))
        if hour is None:
            continue
        
        pnl = t.get("profit_loss", t.get("pnl_usd", 0))
        if pnl is None:
            pnl = 0
        
        hourly[hour]["trades"] += 1
        hourly[hour]["total_pnl"] += pnl
        hourly[hour]["pnls"].append(pnl)
        if pnl > 0:
            hourly[hour]["wins"] += 1
        elif pnl < 0:
            hourly[hour]["losses"] += 1
    
    return hourly

def print_hourly_table(hourly_data, label):
    """Print a formatted hourly breakdown table."""
    if not hourly_data:
        return
    
    print(f"\n{'='*80}")
    print(f"  {label}")
    print(f"{'='*80}")
    print(f"{'Hour(UTC)':>10} {'Trades':>7} {'Wins':>5} {'Losses':>7} {'WinRate':>8} {'TotalPnL':>12} {'AvgPnL':>10} {'Best':>10} {'Worst':>10}")
    print(f"{'-'*80}")
    
    total_trades = sum(d["trades"] for d in hourly_data.values())
    total_pnl = sum(d["total_pnl"] for d in hourly_data.values())
    
    for h in sorted(hourly_data.keys()):
        d = hourly_data[h]
        wr = f"{100*d['wins']/d['trades']:.1f}%" if d['trades'] > 0 else "N/A"
        best = max(d['pnls']) if d['pnls'] else 0
        worst = min(d['pnls']) if d['pnls'] else 0
        print(f"{h:>10} {d['trades']:>7} {d['wins']:>5} {d['losses']:>7} {wr:>8} {d['total_pnl']:>12.2f} {d['total_pnl']/d['trades']:>10.2f} {best:>10.2f} {worst:>10.2f}")
    
    print(f"{'-'*80}")
    print(f"{'TOTAL':>10} {total_trades:>7} {'':>5} {'':>7} {'':>8} {total_pnl:>12.2f} {total_pnl/total_trades if total_trades else 0:>10.2f}")
    
    # Asian session analysis (23:00-00:59 UTC)
    asian_hours = [h for h in hourly_data if h in [23, 0]]
    asian_trades = sum(hourly_data[h]["trades"] for h in asian_hours)
    asian_pnl = sum(hourly_data[h]["total_pnl"] for h in asian_hours)
    asian_wins = sum(hourly_data[h]["wins"] for h in asian_hours)
    print(f"\n  ASIAN SESSION (23:00-00:59 UTC): {asian_trades} trades, {asian_wins} wins, ${asian_pnl:.2f} total PnL")
    
    # Best/worst hours
    sorted_by_pnl = sorted(hourly_data.items(), key=lambda x: x[1]["total_pnl"], reverse=True)
    print(f"\n  TOP 3 PROFITABLE HOURS:")
    for h, d in sorted_by_pnl[:3]:
        print(f"    Hour {h:02d} UTC: ${d['total_pnl']:>8.2f} ({d['trades']} trades, {100*d['wins']/d['trades']:.0f}% win rate)")
    
    sorted_by_pnl_rev = sorted(hourly_data.items(), key=lambda x: x[1]["total_pnl"])
    print(f"  BOTTOM 3 LOSS-MAKING HOURS:")
    for h, d in sorted_by_pnl_rev[:3]:
        print(f"    Hour {h:02d} UTC: ${d['total_pnl']:>8.2f} ({d['trades']} trades, {100*d['wins']/d['trades']:.0f}% win rate)")

# ===== MAIN ANALYSIS =====

print("="*80)
print("  CLAW TRADE — HOURLY PERFORMANCE ANALYSIS (UTC)")
print("="*80)

# 1. trades_detail.json — main backtest (2025)
print("\n--- 1. Main Backtest (trades_detail.json) ---")
td = analyze_trades_file(f"{PROJECT}/trades_detail.json", "Main Backtest (2025)")
if td:
    print_hourly_table(td, "Main Backtest Trades (2025)")

# 2. trade_memory.db — SQLite trades (all time)
print("\n\n--- 2. SQLite Database (trade_memory.db) ---")
import sqlite3
conn = sqlite3.connect(f"{PROJECT}/trade_memory.db")
cursor = conn.execute("""
SELECT 
    CAST(strftime('%H', entry_time) AS INTEGER) AS hour_utc,
    COUNT(*) AS total_trades,
    SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN pnl_usd < 0 THEN 1 ELSE 0 END) AS losses,
    ROUND(SUM(pnl_usd), 2) AS total_pnl,
    ROUND(AVG(pnl_usd), 2) AS avg_pnl,
    ROUND(100.0 * SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS win_rate
FROM trades
WHERE pnl_usd IS NOT NULL
GROUP BY hour_utc
ORDER BY hour_utc
""")
rows = cursor.fetchall()
print(f"{'Hour(UTC)':>10} {'Trades':>7} {'Wins':>5} {'Losses':>7} {'WinRate':>8} {'TotalPnL':>12} {'AvgPnL':>10}")
print(f"{'-'*65}")
total_t = total_w = total_l = 0
total_p = 0.0
for r in rows:
    h, t, w, l, tp, ap, wr = r
    total_t += t; total_w += w; total_l += l; total_p += tp
    print(f"{h:>10} {t:>7} {w:>5} {l:>7} {wr:>7}% {tp:>12.2f} {ap:>10.2f}")
print(f"{'-'*65}")
print(f"{'TOTAL':>10} {total_t:>7} {total_w:>5} {total_l:>7} {'':>8} {total_p:>12.2f}")

# Session breakdown from DB
cursor = conn.execute("""
SELECT session, COUNT(*) as cnt, 
       SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END) as wins,
       SUM(CASE WHEN pnl_usd < 0 THEN 1 ELSE 0 END) as losses,
       ROUND(SUM(pnl_usd), 2) as total_pnl
FROM trades WHERE pnl_usd IS NOT NULL
GROUP BY session ORDER BY session
""")
print(f"\n  SESSION BREAKDOWN (from DB):")
for r in cursor.fetchall():
    s, c, w, l, tp = r
    wr = f"{100*w/c:.1f}%" if c > 0 else "N/A"
    print(f"    {s:>15}: {c:>4} trades, {w:>3}W/{l:>3}L, {wr:>7} win rate, ${tp:>8.2f}")

# Feature winrates
cursor = conn.execute("SELECT * FROM feature_winrates")
print(f"\n  FEATURE WINRATES:")
for r in cursor.fetchall():
    print(f"    {r[1]}: {r[2]} — {r[3]} trades, {r[4]} wins, {r[5]:.1f}% winrate")
conn.close()

# 3. LLM 3-day trades (DeepSeek R1)
print("\n\n--- 3. DeepSeek R1 (3-day backtest) ---")
llm3 = analyze_trades_file(f"{PROJECT}/scratch/llm3day_trades_20260705T214534Z.json", "DeepSeek R1 3-day")
if llm3:
    print_hourly_table(llm3, "DeepSeek R1 (3-day, June 2026)")

# 4. GLM 5.2 1-month trades
print("\n\n--- 4. GLM 5.2 (1-month backtest) ---")
glm = analyze_trades_file(f"{PROJECT}/scratch/glm52_1month_trades_20260705T182247Z.json", "GLM 5.2 1-month")
if glm:
    print_hourly_table(glm, "GLM 5.2 (1-month, June 2026)")

# 5. Mock 3-day trades
print("\n\n--- 5. Mock AI (3-day repro) ---")
mock = analyze_trades_file(f"{PROJECT}/scratch/mock3day_trades_repro.json", "Mock AI 3-day")
if mock:
    print_hourly_table(mock, "Mock AI (3-day repro)")

# 6. Golden Hours analysis
print("\n\n" + "="*80)
print("  GOLDEN HOURS ANALYSIS")
print("="*80)
print("""
  Current is_golden_hour() in orchestrator.py (line 367-369):
    Returns True always — 24/7 trading, no time restrictions.

  Previous Golden Hours filter (in compare_old_vs_new.py line 129-130):
    is_golden_hour(hour): return 1 <= hour <= 22
    This EXCLUDED hours 23:00 and 00:00 (Asian session).

  Asian session = 23:00-00:59 UTC (01:00-02:59 CEST / Austria time)
  This was the period previously filtered out by Golden Hours.
""")

# Combined analysis: which hours were excluded by old Golden Hours?
print("  HOURS PREVIOUSLY EXCLUDED BY GOLDEN HOURS FILTER (23:00, 00:00):")
print("  These are the Asian session hours the user remembers having heavy losses.")
print()

# Check if we have data for hours 23 and 0
for label, data, source in [
    ("Main Backtest (trades_detail.json)", td, "trades_detail.json"),
    ("SQLite DB (all trades)", None, "trade_memory.db"),
    ("DeepSeek R1 3-day", llm3, "llm3day_trades"),
    ("GLM 5.2 1-month", glm, "glm52_1month_trades"),
]:
    if data:
        for h in [23, 0]:
            if h in data:
                d = data[h]
                print(f"  {source} — Hour {h:02d} UTC: {d['trades']} trades, ${d['total_pnl']:.2f} total, {d['wins']}W/{d['losses']}L")
            else:
                print(f"  {source} — Hour {h:02d} UTC: No trades")
    else:
        print(f"  {source} — No data available")

print()
