#!/usr/bin/env python3
"""Unit tests for HouseMoneyLadder class.

Tests:
1. Ladder ขึ้น: 3% → 4.5% → 6% → 8%
2. ลดขั้นเมื่อ DD จาก peak
3. Daily stop (≥8% loss) → is_trading_allowed() = False
4. Weekly stop (≥15% loss) → is_trading_allowed() = False
5. Floor 2.0%
6. State persistence (save/load risk_state.json)
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from risk_manager import HouseMoneyLadder


def test_ladder_up():
    """Test ladder steps: 3% → 4.5% → 6% → 8%"""
    ladder = HouseMoneyLadder(initial_equity=10000.0, state_dir=tempfile.mkdtemp())

    # Baseline: 0% gain → 3.0%
    risk = ladder.get_risk_pct(10000.0)
    assert abs(risk - 3.0) < 0.01, f"Expected 3.0%, got {risk}%"
    print(f"  ✅ Baseline (0% gain): {risk}% (expected 3.0%)")

    # +25% gain → 4.5%
    risk = ladder.get_risk_pct(12500.0)
    assert abs(risk - 4.5) < 0.01, f"Expected 4.5%, got {risk}%"
    print(f"  ✅ +25% gain: {risk}% (expected 4.5%)")

    # +50% gain → 6.0%
    risk = ladder.get_risk_pct(15000.0)
    assert abs(risk - 6.0) < 0.01, f"Expected 6.0%, got {risk}%"
    print(f"  ✅ +50% gain: {risk}% (expected 6.0%)")

    # +100% gain → 8.0%
    risk = ladder.get_risk_pct(20000.0)
    assert abs(risk - 8.0) < 0.01, f"Expected 8.0%, got {risk}%"
    print(f"  ✅ +100% gain: {risk}% (expected 8.0%)")

    # +150% gain → still 8.0% (cap)
    risk = ladder.get_risk_pct(25000.0)
    assert abs(risk - 8.0) < 0.01, f"Expected 8.0%, got {risk}%"
    print(f"  ✅ +150% gain (cap): {risk}% (expected 8.0%)")

    print("  ✅ LADDER UP: PASS")


def test_ladder_down():
    """Test reducing risk when in drawdown from peak"""
    ladder = HouseMoneyLadder(initial_equity=10000.0, state_dir=tempfile.mkdtemp())

    # First go up to +50% (peak = 15000)
    ladder.get_risk_pct(15000.0)
    assert abs(ladder.equity_peak - 15000.0) < 0.01

    # Now drop -10% from peak (15000 → 13500)
    # gain from baseline = (13500-10000)/10000 = +35% → still in +25% bracket
    # But we're -10% from peak → reduce 1 step: 3.0 - 1.0 = 2.0
    risk = ladder.get_risk_pct(13500.0)
    assert abs(risk - 2.0) < 0.01, f"Expected 2.0% (1 step down), got {risk}%"
    print(f"  ✅ -10% from peak (13500): {risk}% (expected 2.0%)")

    # Drop -20% from peak (15000 → 12000)
    # gain from baseline = (12000-10000)/10000 = +20% → still positive
    # But -20% from peak → reduce 2 steps: 3.0 - 2.0 = 1.0 → floor 2.0
    risk = ladder.get_risk_pct(12000.0)
    assert abs(risk - 2.0) < 0.01, f"Expected 2.0% (floor), got {risk}%"
    print(f"  ✅ -20% from peak (12000): {risk}% (expected 2.0% floor)")

    # Drop below baseline (9000) — still floor 2.0%
    risk = ladder.get_risk_pct(9000.0)
    assert abs(risk - 2.0) < 0.01, f"Expected 2.0% (floor), got {risk}%"
    print(f"  ✅ Below baseline (9000): {risk}% (expected 2.0% floor)")

    print("  ✅ LADDER DOWN: PASS")


def test_daily_stop():
    """Test daily loss ≥8% → is_trading_allowed() = False"""
    ladder = HouseMoneyLadder(initial_equity=10000.0, state_dir=tempfile.mkdtemp())

    # Set a specific time for determinism
    base_time = datetime(2024, 1, 15, 10, 0, 0)  # Monday
    ladder.set_current_time(base_time)

    # Start the day at 10000
    ladder.update(10000.0)
    assert ladder.is_trading_allowed() == True
    print("  ✅ Day start: trading allowed")

    # Lose 7% — still allowed
    ladder.update(9300.0)  # -7% from day start
    assert ladder.is_trading_allowed() == True
    print(f"  ✅ -7% loss: trading allowed (daily_pnl={ladder._day_pnl:.2f})")

    # Lose 9% — should stop
    ladder.update(9100.0)  # -9% from day start
    assert ladder.is_trading_allowed() == False
    print(f"  ✅ -9% loss: trading STOPPED (daily_pnl={ladder._day_pnl:.2f})")

    # Next day — should reset
    next_day = base_time + timedelta(days=1)
    ladder.set_current_time(next_day)
    ladder.update(9100.0)  # same equity, new day
    assert ladder.is_trading_allowed() == True
    print(f"  ✅ Next day: trading allowed again")

    print("  ✅ DAILY STOP: PASS")


def test_weekly_stop():
    """Test weekly loss ≥15% → is_trading_allowed() = False"""
    ladder = HouseMoneyLadder(initial_equity=10000.0, state_dir=tempfile.mkdtemp())

    # Monday — start at 10000
    monday = datetime(2024, 1, 15, 10, 0, 0)  # Monday
    ladder.set_current_time(monday)
    ladder.update(10000.0)
    assert ladder.is_trading_allowed() == True
    print(f"  ✅ Monday start: trading allowed")

    # Monday — lose 5% (still within daily limit)
    ladder.update(9500.0)
    assert ladder.is_trading_allowed() == True
    print(f"  ✅ Monday -5%: trading allowed (week_pnl={ladder._week_pnl:.2f})")

    # Tuesday — lose another 5% (total -10% weekly, still OK)
    tuesday = monday + timedelta(days=1)
    ladder.set_current_time(tuesday)
    ladder.update(9500.0)  # same equity, new day reset
    assert ladder.is_trading_allowed() == True
    # Now lose 4% on Tuesday (total -9% from week start)
    ladder.update(9100.0)
    assert ladder.is_trading_allowed() == True
    print(f"  ✅ Tuesday -9% weekly: trading allowed (week_pnl={ladder._week_pnl:.2f})")

    # Wednesday — lose another 7% (total -16% weekly → stop)
    wednesday = monday + timedelta(days=2)
    ladder.set_current_time(wednesday)
    ladder.update(9100.0)  # same equity, new day reset
    assert ladder.is_trading_allowed() == True
    # Now lose 7% on Wednesday
    ladder.update(8400.0)
    assert ladder.is_trading_allowed() == False
    print(f"  ✅ Wednesday -16% weekly: trading STOPPED (week_pnl={ladder._week_pnl:.2f})")

    # Thursday — still same week, should still be stopped
    thursday = monday + timedelta(days=3)
    ladder.set_current_time(thursday)
    ladder.update(8400.0)
    assert ladder.is_trading_allowed() == False
    print(f"  ✅ Thursday (same week): still STOPPED")

    # Next Monday — should reset
    next_monday = monday + timedelta(days=7)
    ladder.set_current_time(next_monday)
    ladder.update(8400.0)
    assert ladder.is_trading_allowed() == True
    print(f"  ✅ Next Monday: trading allowed again")

    print("  ✅ WEEKLY STOP: PASS")


def test_floor():
    """Test floor at 2.0%"""
    ladder = HouseMoneyLadder(initial_equity=10000.0, state_dir=tempfile.mkdtemp())

    # Go up to +50% first
    ladder.get_risk_pct(15000.0)

    # Massive drawdown -50% from peak (15000 → 7500)
    risk = ladder.get_risk_pct(7500.0)
    assert abs(risk - 2.0) < 0.01, f"Expected 2.0% floor, got {risk}%"
    print(f"  ✅ Massive DD (7500): {risk}% (expected 2.0% floor)")

    # Even at 1 cent
    risk = ladder.get_risk_pct(1.0)
    assert abs(risk - 2.0) < 0.01, f"Expected 2.0% floor, got {risk}%"
    print(f"  ✅ Near zero (1.0): {risk}% (expected 2.0% floor)")

    print("  ✅ FLOOR: PASS")


def test_state_persistence():
    """Test save/load state to risk_state.json"""
    tmpdir = tempfile.mkdtemp()

    # Create ladder, set state, save
    ladder1 = HouseMoneyLadder(initial_equity=10000.0, state_dir=tmpdir)
    ladder1.get_risk_pct(15000.0)  # peak = 15000
    ladder1.get_risk_pct(12000.0)  # drawdown
    ladder1.save_state()

    # Verify file exists
    state_path = os.path.join(tmpdir, "risk_state.json")
    assert os.path.exists(state_path), f"State file not found at {state_path}"
    print(f"  ✅ State file created at {state_path}")

    # Read raw file to verify contents
    with open(state_path) as f:
        raw = json.load(f)
    print(f"  ✅ State contents: baseline={raw['baseline_equity']}, peak={raw['equity_peak']}")

    # Create new ladder, should load state
    ladder2 = HouseMoneyLadder(initial_equity=0.0, state_dir=tmpdir)
    assert abs(ladder2.baseline_equity - 10000.0) < 0.01, \
        f"Expected baseline 10000, got {ladder2.baseline_equity}"
    assert abs(ladder2.equity_peak - 15000.0) < 0.01, \
        f"Expected peak 15000, got {ladder2.equity_peak}"
    print(f"  ✅ Loaded state: baseline={ladder2.baseline_equity}, peak={ladder2.equity_peak}")

    # Risk calculation should work from loaded state
    risk = ladder2.get_risk_pct(12000.0)
    assert abs(risk - 2.0) < 0.01, f"Expected 2.0% from loaded state, got {risk}%"
    print(f"  ✅ Risk from loaded state: {risk}% (expected 2.0%)")

    # Cleanup
    os.remove(state_path)
    os.rmdir(tmpdir)

    print("  ✅ STATE PERSISTENCE: PASS")


def test_explain():
    """Test explain() diagnostic output"""
    ladder = HouseMoneyLadder(initial_equity=10000.0, state_dir=tempfile.mkdtemp())

    # Baseline
    info = ladder.explain(10000.0)
    assert info["ladder_step"] == "baseline (3.0%)"
    assert info["trading_allowed"] == True
    print(f"  ✅ Explain baseline: {info['ladder_step']}")

    # +50%
    info = ladder.explain(15000.0)
    assert "+50%" in info["ladder_step"]
    print(f"  ✅ Explain +50%: {info['ladder_step']}")

    # Daily stop triggered
    base_time = datetime(2024, 1, 15, 10, 0, 0)
    ladder.set_current_time(base_time)
    ladder.update(10000.0)
    ladder.update(9000.0)  # -10%
    info = ladder.explain(9000.0)
    assert info["daily_stop_triggered"] == True
    assert info["trading_allowed"] == False
    print(f"  ✅ Explain daily stop: daily_loss={info['daily_loss_pct']}%, "
          f"stop={info['daily_stop_triggered']}, allowed={info['trading_allowed']}")

    print("  ✅ EXPLAIN: PASS")


def main():
    print("=" * 60)
    print("🧪 HouseMoneyLadder Unit Tests")
    print("=" * 60)
    print()

    tests = [
        ("Ladder Up (3→4.5→6→8)", test_ladder_up),
        ("Ladder Down (DD reduction)", test_ladder_down),
        ("Daily Stop (≥8%)", test_daily_stop),
        ("Weekly Stop (≥15%)", test_weekly_stop),
        ("Floor (2.0%)", test_floor),
        ("State Persistence", test_state_persistence),
        ("Explain Diagnostics", test_explain),
    ]

    passed = 0
    failed = 0

    for name, func in tests:
        print(f"📋 {name}")
        try:
            func()
            passed += 1
            print()
        except Exception as e:
            print(f"  ❌ FAILED: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
            print()

    print("=" * 60)
    print(f"Results: {passed} passed, {failed} failed, {len(tests)} total")
    print("=" * 60)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
