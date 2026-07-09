#!/usr/bin/env python3
"""
Backtest comparison: OLD (MAX_OPEN_POSITIONS=1, no escalating) vs NEW (MAX=3, escalating +3%, adaptive 2h interval when positions open).
24-month backtest, Mock AI only (deterministic, pure-math agents).

Uses the REAL Backtester class from src/backtester.py and the REAL Mock AI logic
from src/agents.py (BullAgent/BearAgent/CEOAgent mock branches), but runs them
on an injected H1 dataframe (resampled from mt5_m15_data.csv) instead of going
through the heavy MasterOrchestrator (which loads MT5 connector, live positions,
etc. and has a bug where escalating confidence checks self.open_positions which
is empty in BACKTEST mode — trades actually live in self.backtester.open_positions).

This makes the comparison deterministic and isolates exactly the three variables
the user wants to A/B test: MAX_OPEN_POSITIONS, escalating confidence, and the
adaptive analysis interval.
"""
import sys, os, json, logging
from pathlib import Path
import pandas as pd
import numpy as np

# Project paths
PROJECT_ROOT = Path("/home/tktf/Claw_Trade")
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

# Force mock AI everywhere BEFORE importing agents
os.environ["USE_MOCK_AI"] = "true"
os.environ["USE_TRAILING_STOP"] = "true"
os.environ["TRAIL_BREAKEVEN_TRIGGER"] = "1.0"
os.environ["TRAIL_LOCK_TRIGGER"] = "2.0"
os.environ["TRAIL_STEP"] = "10.0"
os.environ["USE_ATR_SL"] = "true"
os.environ["USE_DCA"] = "false"  # isolate trading edge, no cash injections

# Reduce log noise
logging.basicConfig(level=logging.WARNING)
logging.getLogger("backtester").setLevel(logging.WARNING)

from backtester import Backtester, BacktestStats
from agents import QuantAnalyst, NewsAnalyst, BullAgent, BearAgent, CEOAgent

# ----- Replicates MasterOrchestrator helper math (deterministic) -----
def determine_regime(recent: pd.DataFrame) -> str:
    if len(recent) < 20:
        return "TRENDING"
    latest = recent.iloc[-1]
    atr_value = latest.get("atr", 2.0)
    atr_series = recent["atr"].dropna()
    if len(atr_series) > 10:
        atr_percentile = (atr_series < atr_value).mean()
        if atr_percentile > 0.80:
            return "HIGH_VOLATILITY"
    volume = latest.get("volume", 1000)
    avg_volume = recent["volume"].tail(20).mean()
    if avg_volume > 0 and (volume / avg_volume) < 0.15:
        return "LOW_LIQUIDITY"
    ema_50 = latest.get("ema_50", latest["close"])
    ema_200 = latest.get("ema_200", latest["close"])
    if abs(ema_50 - ema_200) / ema_200 > 0.015:
        return "TRENDING"
    return "RANGING"

def detect_market_structure(df: pd.DataFrame):
    highs = df["high"].values; lows = df["low"].values
    sh, sl = [], []
    for i in range(2, len(df) - 2):
        if highs[i] > highs[i-1] and highs[i] > highs[i-2] and highs[i] > highs[i+1] and highs[i] > highs[i+2]:
            sh.append((i, highs[i]))
        if lows[i] < lows[i-1] and lows[i] < lows[i-2] and lows[i] < lows[i+1] and lows[i] < lows[i+2]:
            sl.append((i, lows[i]))
    if not sh or not sl:
        return df["high"].max(), df["low"].min()
    recent_sh = [s for s in sh if s[0] > len(df) - 200]
    recent_sl = [s for s in sl if s[0] > len(df) - 200]
    if not recent_sh or not recent_sl:
        return df["high"].max(), df["low"].min()
    return max(recent_sh, key=lambda x: x[1])[1], min(recent_sl, key=lambda x: x[1])[1]

def fib_levels(recent: pd.DataFrame):
    if len(recent) < 50:
        return {}
    high, low = detect_market_structure(recent)
    diff = high - low
    if diff == 0:
        return {}
    return {"0.0% (High)": high, "100.0% (Low)": low,
            "23.6%": high - 0.236*diff, "38.2%": high - 0.382*diff,
            "50.0%": high - 0.5*diff, "61.8%": high - 0.618*diff,
            "78.6%": high - 0.786*diff, "88.7%": high - 0.887*diff}

def fib_circles(recent: pd.DataFrame, current_price: float):
    if len(recent) < 50:
        return "neutral"
    highs = recent["high"].values; lows = recent["low"].values
    sh, sl = [], []
    for i in range(2, len(recent) - 2):
        if highs[i] > highs[i-1] and highs[i] > highs[i-2] and highs[i] > highs[i+1] and highs[i] > highs[i+2]:
            sh.append((i, highs[i]))
        if lows[i] < lows[i-1] and lows[i] < lows[i-2] and lows[i] < lows[i+1] and lows[i] < lows[i+2]:
            sl.append((i, lows[i]))
    recent_sh = [s for s in sh if s[0] > len(recent) - 200]
    recent_sl = [s for s in sl if s[0] > len(recent) - 200]
    if not recent_sh or not recent_sl:
        return "neutral"
    i_high, high = max(recent_sh, key=lambda x: x[1])
    i_low, low = min(recent_sl, key=lambda x: x[1])
    i_current = len(recent) - 1
    dt = abs(i_high - i_low); dp = abs(high - low)
    if dt == 0 or dp == 0:
        return "neutral"
    if i_low < i_high:
        i_center, p_center = i_low, low
    else:
        i_center, p_center = i_high, high
    dx = (i_current - i_center) / dt
    dy = (current_price - p_center) / dp
    d = (dx**2 + dy**2)**0.5
    r = d / 1.41421356
    margin = 0.05
    if abs(r - 0.382) < margin or abs(r - 0.618) < margin:
        return "fibo_circle_golden"
    if abs(r - 0.786) < margin or abs(r - 0.887) < margin:
        return "fibo_circle_reversal"
    if abs(r - 1.0) < margin or abs(r - 1.618) < margin:
        return "fibo_circle_extreme"
    return "neutral"

def is_golden_hour(hour: int) -> bool:
    return 1 <= hour <= 22


# ----- Numpy-accelerated versions of the orchestrator helpers -----
def _determine_regime_np(high, low, close, vol, atr, ema50, ema200):
    if len(close) < 20:
        return "TRENDING"
    atr_value = atr[-1]
    atr_series = atr[~np.isnan(atr)]
    if len(atr_series) > 10:
        atr_percentile = (atr_series < atr_value).mean()
        if atr_percentile > 0.80:
            return "HIGH_VOLATILITY"
    volume = vol[-1]
    avg_volume = vol[-20:].mean()
    if avg_volume > 0 and (volume / avg_volume) < 0.15:
        return "LOW_LIQUIDITY"
    e50, e200 = ema50[-1], ema200[-1]
    if e200 > 0 and abs(e50 - e200) / e200 > 0.015:
        return "TRENDING"
    return "RANGING"

def _detect_structure_np(high, low):
    sh, sl = [], []
    for i in range(2, len(high) - 2):
        if high[i] > high[i-1] and high[i] > high[i-2] and high[i] > high[i+1] and high[i] > high[i+2]:
            sh.append((i, high[i]))
        if low[i] < low[i-1] and low[i] < low[i-2] and low[i] < low[i+1] and low[i] < low[i+2]:
            sl.append((i, low[i]))
    if not sh or not sl:
        return high.max(), low.min()
    n = len(high)
    recent_sh = [s for s in sh if s[0] > n - 200]
    recent_sl = [s for s in sl if s[0] > n - 200]
    if not recent_sh or not recent_sl:
        return high.max(), low.min()
    return max(recent_sh, key=lambda x: x[1])[1], min(recent_sl, key=lambda x: x[1])[1]

def _fib_circles_np(high, low, current_price):
    if len(high) < 50:
        return "neutral"
    sh, sl = [], []
    for i in range(2, len(high) - 2):
        if high[i] > high[i-1] and high[i] > high[i-2] and high[i] > high[i+1] and high[i] > high[i+2]:
            sh.append((i, high[i]))
        if low[i] < low[i-1] and low[i] < low[i-2] and low[i] < low[i+1] and low[i] < low[i+2]:
            sl.append((i, low[i]))
    n = len(high)
    recent_sh = [s for s in sh if s[0] > n - 200]
    recent_sl = [s for s in sl if s[0] > n - 200]
    if not recent_sh or not recent_sl:
        return "neutral"
    i_high, hh = max(recent_sh, key=lambda x: x[1])
    i_low, ll = min(recent_sl, key=lambda x: x[1])
    i_current = n - 1
    dt = abs(i_high - i_low); dp = abs(hh - ll)
    if dt == 0 or dp == 0:
        return "neutral"
    if i_low < i_high:
        i_center, p_center = i_low, ll
    else:
        i_center, p_center = i_high, hh
    dx = (i_current - i_center) / dt
    dy = (current_price - p_center) / dp
    d = (dx**2 + dy**2)**0.5
    r = d / 1.41421356
    margin = 0.05
    if abs(r - 0.382) < margin or abs(r - 0.618) < margin:
        return "fibo_circle_golden"
    if abs(r - 0.786) < margin or abs(r - 0.887) < margin:
        return "fibo_circle_reversal"
    if abs(r - 1.0) < margin or abs(r - 1.618) < margin:
        return "fibo_circle_extreme"
    return "neutral"


# ----- The comparison backtester -----
class SystemComparison:
    def __init__(self, market_data: pd.DataFrame, config: dict):
        self.market_data = market_data
        self.config = config
        self.quant = QuantAnalyst()
        self.news = NewsAnalyst()
        self.bull = BullAgent()
        self.bear = BearAgent()
        self.ceo = CEOAgent()
        self.bt = Backtester(initial_balance=config["INITIAL_BALANCE"],
                             max_open_positions=config["MAX_OPEN_POSITIONS"])
        # Pre-extract numpy arrays for O(1) windowed access (avoids O(n) .loc slicing per bar)
        self._n = len(market_data)
        self._high = market_data["high"].values
        self._low = market_data["low"].values
        self._open = market_data["open"].values
        self._close = market_data["close"].values
        self._vol = market_data["volume"].values
        self._rsi = market_data["rsi"].values
        self._macd = market_data["macd"].values
        self._macd_signal = market_data["macd_signal"].values
        self._ema5 = market_data["ema_5"].values
        self._sma36 = market_data["sma_36"].values
        self._bbu = market_data["bb_upper"].values
        self._bbl = market_data["bb_lower"].values
        self._ema50 = market_data["ema_50"].values
        self._ema200 = market_data["ema_200"].values
        self._emamacro = market_data["ema_macro"].values
        self._atr = market_data["atr"].values
        self._index = market_data.index
        self._norm = market_data.index.normalize()

    def _window(self, idx: int, n: int):
        """Return numpy views for window [max(0,idx-n), idx]."""
        start = max(0, idx - n + 1)
        return slice(start, idx + 1)

    def _sizing(self, decision, confidence, reasoning, sl_distance, balance, current_dd):
        """Replicate orchestrator dynamic sizing (lot multipliers, DD guard)."""
        contract_size = 100.0
        risk_percent = self.config["POSITION_SIZE_PERCENT"]
        if current_dd > 0.50:
            risk_percent = min(risk_percent, 5.0)
        elif current_dd > 0.30:
            risk_percent = min(risk_percent, 10.0)
        risk_amount = balance * (risk_percent / 100.0)
        computed_lot = risk_amount / (sl_distance * contract_size)
        lot_size = max(0.01, round(computed_lot, 2))
        if "[OVERRIDE_LOT_MULTIPLIER=3.0]" in reasoning:
            lot_size *= 3.0
        elif confidence >= 0.95:
            lot_size *= 3.0
        elif confidence >= 0.90:
            lot_size *= 2.0
        return lot_size

    def analyze_at(self, idx: int) -> bool:
        """Run one analysis tick at bar index `idx`. Returns True if a trade was executed.
        Uses pre-extracted numpy arrays + integer slices for O(1) window access."""
        ts = self._index[idx]
        close = self._close[idx]
        row_open = self._open[idx]
        row_high = self._high[idx]
        row_low = self._low[idx]

        # Daily / hourly slices via integer slicing (O(1), no .loc)
        d_slice = self._window(idx, 1200)
        if d_slice.start < 60:  # need >=60 bars of warmup
            return False
        d_high = self._high[d_slice]
        d_low = self._low[d_slice]
        d_close = self._close[d_slice]
        d_open = self._open[d_slice]
        d_vol = self._vol[d_slice]
        d_atr = self._atr[d_slice]
        d_rsi = self._rsi[d_slice]
        d_macd = self._macd[d_slice]
        d_msig = self._macd_signal[d_slice]
        d_ema50 = self._ema50[d_slice]
        d_ema200 = self._ema200[d_slice]
        d_norm = self._norm[d_slice]

        regime = _determine_regime_np(d_high, d_low, d_close, d_vol, d_atr, d_ema50, d_ema200)
        if regime == "LOW_LIQUIDITY":
            return False
        if not is_golden_hour(ts.hour):
            return False
        # Daily trade cap (count entries in last 24h)
        cutoff = ts - pd.Timedelta(hours=24)
        recent_count = sum(1 for t in self.bt.trades if pd.to_datetime(t.entry_time) >= cutoff)
        if recent_count >= self.config["MAX_DAILY_TRADES"]:
            return False

        # Market structure + fib levels on the daily window
        high, low = _detect_structure_np(d_high, d_low)
        fl = {"0.0% (High)": high, "100.0% (Low)": low}
        diff = high - low
        fibo_zone = "neutral"
        if diff > 0:
            pct = (high - close) / diff
            if 0.236 <= pct <= 0.382: fibo_zone = "equilibrium"
            elif 0.50 <= pct <= 0.618: fibo_zone = "discount_premium"
            elif 0.786 <= pct <= 0.887: fibo_zone = "all_in_market_maker"
        fc = _fib_circles_np(d_high, d_low, close)

        # MACD crossover (last 2 candles)
        macd_cross = "neutral"
        n = len(d_close)
        if n >= 4:
            for i in (-1, -2):
                pm, ps = d_macd[i-1], d_msig[i-1]
                cm, cs = d_macd[i], d_msig[i]
                if pm <= ps and cm > cs:
                    macd_cross = "bullish_cross"; break
                if pm >= ps and cm < cs:
                    macd_cross = "bearish_cross"; break

        # Daily wicks (same-day aggregation)
        day_mask = (d_norm == ts.normalize())
        if day_mask.any():
            d1_open = d_open[day_mask][0]
            d1_high = d_high[day_mask].max()
            d1_low = d_low[day_mask].min()
        else:
            d1_open, d1_high, d1_low = row_open, row_high, row_low
        if close >= d1_open:
            d1_upper_wick = d1_high - close
            d1_lower_wick = d1_open - d1_low
        else:
            d1_upper_wick = d1_high - d1_open
            d1_lower_wick = close - d1_low

        # Structure-based S/R (last 60 bars, excluding current)
        sr_n = 60
        sr_start = max(0, idx - 1 - sr_n)
        sr_end = idx - 1
        sr_high = self._high[sr_start:sr_end+1]
        sr_low = self._low[sr_start:sr_end+1]
        tolerance = close * 0.003
        swing_lows, swing_highs = [], []
        if len(sr_high) >= 5:
            for i in range(2, len(sr_high) - 2):
                lo = sr_low
                if lo[i] <= lo[i-1] and lo[i] <= lo[i-2] and lo[i] <= lo[i+1] and lo[i] <= lo[i+2]:
                    swing_lows.append(lo[i])
                hi = sr_high
                if hi[i] >= hi[i-1] and hi[i] >= hi[i-2] and hi[i] >= hi[i+1] and hi[i] >= hi[i+2]:
                    swing_highs.append(hi[i])
        sup_levels = [x for x in swing_lows if sum(1 for s in swing_lows if abs(s-x) <= tolerance) >= 2 and x < close]
        res_levels = [x for x in swing_highs if sum(1 for s in swing_highs if abs(s-x) <= tolerance) >= 2 and x > close]
        local_support = max(sup_levels) if sup_levels else (sr_low.min() if len(sr_low) else row_low)
        local_resistance = min(res_levels) if res_levels else (sr_high.max() if len(sr_high) else row_high)

        indicators = {
            "close": close, "open": row_open,
            "rsi": self._rsi[idx],
            "macd": self._macd[idx], "macd_signal": self._macd_signal[idx],
            "macd_cross": macd_cross,
            "fibo_zone": fibo_zone, "fibo_circle_zone": fc,
            "ema_5": self._ema5[idx], "sma_36": self._sma36[idx],
            "bb_upper": self._bbu[idx], "bb_lower": self._bbl[idx],
            "ema_50": self._ema50[idx], "ema_200": self._ema200[idx],
            "ema_macro": self._emamacro[idx],
            "fib_levels": fl,
            "hour": ts.hour,
            "d1_upper_wick": d1_upper_wick, "d1_lower_wick": d1_lower_wick,
            "local_support": local_support, "local_resistance": local_resistance,
        }

        # Market context string (last 10 bars) — keep cheap
        ctx_start = max(0, idx - 9)
        market_context = "Latest candles:\n"
        for j in range(ctx_start, idx + 1):
            market_context += f"  {self._index[j]}: C={self._close[j]:.2f}, RSI={self._rsi[j]:.1f}, MACD={self._macd[j]:.4f}\n"

        qr = self.quant.analyze(market_context, indicators)
        nr = self.news.analyze()
        bull_res = self.bull.advocate(qr, nr)
        bear_res = self.bear.advocate(qr, nr)
        bull_case = {"conviction_score": bull_res.confidence, "reasoning": bull_res.reasoning}
        bear_case = {"conviction_score": bear_res.confidence, "reasoning": bear_res.reasoning}
        ceo_res = self.ceo.decide(qr, nr, bull_case, bear_case, regime, [])

        decision = ceo_res.get("decision", "NO_TRADE")
        confidence = ceo_res.get("confidence", 0.5)
        reasoning = ceo_res.get("reasoning", "")

        if decision not in ("BUY", "SELL") or confidence < self.config["MIN_CONFIDENCE"]:
            return False

        # --- NEW-SYSTEM ONLY: escalating confidence gating ---
        num_open = len(self.bt.open_positions)
        if self.config.get("ESCALATING_CONFIDENCE", False) and num_open > 0:
            required = self.config["MIN_CONFIDENCE"] + (num_open * self.config["ESCALATION_STEP"])
            if confidence < required:
                return False

        # ATR SL
        rr = self.config["RISK_REWARD_RATIO"]
        atr_period = self.config["ATR_PERIOD"]
        atr_tail = self._atr[max(0, idx-atr_period):idx+1]
        atr_value = atr_tail.mean() if len(atr_tail) > 0 else 20.0
        min_sl = self.config["MIN_SL_USD"]
        sl_distance = max(atr_value * self.config["ATR_SL_MULTIPLIER"], min_sl)
        execution_price = close
        if decision == "BUY":
            structure_sl = local_support - 2.0
            raw_sl = execution_price - sl_distance
            sl_price = min(raw_sl, structure_sl) if structure_sl < execution_price else raw_sl
            sl_distance = execution_price - sl_price
            tp_price = execution_price + sl_distance * rr
        else:
            structure_sl = local_resistance + 2.0
            raw_sl = execution_price + sl_distance
            sl_price = max(raw_sl, structure_sl) if structure_sl > execution_price else raw_sl
            sl_distance = sl_price - execution_price
            tp_price = execution_price - sl_distance * rr

        # Tight SL override
        if "[TIGHT_SL=True]" in reasoning:
            sl_distance = 3.0
            if decision == "BUY":
                sl_price = execution_price - 3.0
                tp_price = execution_price + 30.0
            else:
                sl_price = execution_price + 3.0
                tp_price = execution_price - 30.0

        balance = self.bt.current_balance
        peak = max(self.bt.equity_curve) if self.bt.equity_curve else balance
        current_dd = (peak - balance) / peak if peak > 0 else 0.0
        lot_size = self._sizing(decision, confidence, reasoning, sl_distance, balance, current_dd)

        return self.bt.execute_trade(
            timestamp=str(ts), price=close, signal=decision,
            position_size=lot_size, stop_loss=sl_price, take_profit=tp_price,
            trailing_trigger=0.0, trailing_lock=0.0, original_sl_distance=sl_distance,
        )

    def run(self) -> dict:
        """Walk the H1 series. Stop checks EVERY bar; analysis on the configured cadence."""
        base_interval = self.config["ANALYSIS_INTERVAL_BARS"]  # 1 = every H1, 2 = every 2 H1
        last_analysis_idx = -999
        for idx in range(self._n):
            ts = self._index[idx]
            # Always check stops (no look-ahead) — pass numpy scalars
            if self.bt.open_positions:
                try:
                    self.bt.check_stop_levels(str(ts), self._close[idx], self._high[idx], self._low[idx])
                except Exception:
                    pass
            # Analysis cadence: base interval, but 2x (every 2h) when a position is open (NEW system)
            interval = base_interval
            if self.config.get("ADAPTIVE_INTERVAL_WHEN_OPEN", False) and self.bt.open_positions:
                interval = base_interval * 2
            if idx - last_analysis_idx >= interval:
                try:
                    self.analyze_at(idx)
                except Exception:
                    pass
                last_analysis_idx = idx
        # Close leftovers at last price
        if self.bt.open_positions:
            last_price = self._close[-1]
            self.bt.close_all_positions(str(self._index[-1]), last_price)
        return self._summary()

    def _summary(self) -> dict:
        s = self.bt.calculate_stats()
        months = (self.market_data.index[-1] - self.market_data.index[0]).days / 30.4375
        return {
            "initial_balance": self.bt.initial_balance,
            "total_deposited": self.bt.total_deposited,
            "final_balance": self.bt.current_balance,
            "net_profit": s.net_profit,
            "return_pct": s.return_pct,
            "total_trades": s.total_trades,
            "winning_trades": s.winning_trades,
            "losing_trades": s.losing_trades,
            "win_rate": round(s.win_rate, 2),
            "profit_factor": round(s.profit_factor, 2) if s.profit_factor != float("inf") else 999.0,
            "gross_profit": round(s.gross_profit, 2),
            "gross_loss": round(s.gross_loss, 2),
            "max_drawdown": round(s.max_drawdown, 2),
            "max_drawdown_pct": round(s.max_drawdown_pct, 2),
            "sharpe": round(s.sharpe_ratio, 2),
            "avg_profit_per_trade": round(s.avg_profit_per_trade, 2),
            "buy_trades": s.buy_trades, "sell_trades": s.sell_trades,
            "months": round(months, 1),
            "avg_trades_per_month": round(s.total_trades / months, 2) if months > 0 else 0,
        }


def load_h1_data() -> pd.DataFrame:
    """Resample mt5_m15_data.csv to H1, compute indicators (mirrors DataHandler)."""
    df = pd.read_csv(PROJECT_ROOT / "mt5_m15_data.csv", sep="\t")
    df["datetime"] = pd.to_datetime(df["<DATE>"] + " " + df["<TIME>"])
    df = df.sort_values("datetime").set_index("datetime")
    df = df.rename(columns={"<OPEN>":"open","<HIGH>":"high","<LOW>":"low","<CLOSE>":"close","<TICKVOL>":"volume"})
    df = df[["open","high","low","close","volume"]]
    h1 = df.resample("1h").agg({"open":"first","high":"max","low":"min","close":"last","volume":"sum"}).dropna()
    # Keep only real trading hours (drop rows where volume is 0 / weekend gaps)
    h1 = h1[h1["volume"] > 0]
    # Indicator warmup buffer: include ~60 days before the window
    start = pd.Timestamp("2024-07-01") - pd.Timedelta(days=90)
    end = pd.Timestamp("2026-07-01")
    h1 = h1.loc[start:end]
    # Technicals (same as DataHandler.calculate_technical_indicators + EMA extensions)
    delta = h1["close"].diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss
    h1["rsi"] = 100 - (100 / (1 + rs))
    e12 = h1["close"].ewm(span=12, adjust=False).mean()
    e26 = h1["close"].ewm(span=26, adjust=False).mean()
    h1["macd"] = e12 - e26
    h1["macd_signal"] = h1["macd"].ewm(span=9, adjust=False).mean()
    h1["macd_hist"] = h1["macd"] - h1["macd_signal"]
    bb_period = 14
    bb_mid = h1["close"].rolling(bb_period).mean()
    bb_std = h1["close"].rolling(bb_period).std()
    h1["bb_upper"] = bb_mid + 2 * bb_std
    h1["bb_lower"] = bb_mid - 2 * bb_std
    h1["ema_5"] = h1["close"].ewm(span=5, adjust=False).mean()
    h1["sma_36"] = h1["close"].rolling(36).mean()
    h1["ema_50"] = h1["close"].ewm(span=50, adjust=False).mean()
    h1["ema_200"] = h1["close"].ewm(span=200, adjust=False).mean()
    h1["ema_macro"] = h1["close"].ewm(span=288, adjust=False).mean()
    hl = h1["high"] - h1["low"]
    hc = abs(h1["high"] - h1["close"].shift())
    lc = abs(h1["low"] - h1["close"].shift())
    h1["tr"] = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    h1["atr"] = h1["tr"].rolling(14).mean()
    h1["volume_sma"] = h1["volume"].rolling(20).mean()
    h1 = h1.dropna()
    # Slice to the actual 24-month window AFTER indicators are computed (warmup retained)
    h1 = h1.loc["2024-07-01":"2026-07-01"]
    return h1


def main():
    print("Loading and resampling M15 -> H1 (24-month window 2024-07 -> 2026-07)...")
    h1 = load_h1_data()
    print(f"H1 candles in window: {len(h1)}  ({h1.index[0]} -> {h1.index[-1]})")

    base_config = {
        "INITIAL_BALANCE": 10000.0,
        "POSITION_SIZE_PERCENT": 17.0,
        "RISK_REWARD_RATIO": 3.0,
        "ATR_PERIOD": 5,
        "ATR_SL_MULTIPLIER": 1.0,
        "MIN_SL_USD": 5.0,
        "MAX_DAILY_TRADES": 5,
        "MIN_CONFIDENCE": 0.78,
    }

    # OLD system: MAX_OPEN_POSITIONS=1, no escalating, analyze every 1h
    OLD = dict(base_config)
    OLD.update({
        "MAX_OPEN_POSITIONS": 1,
        "ESCALATING_CONFIDENCE": False,
        "ESCALATION_STEP": 0.0,
        "ANALYSIS_INTERVAL_BARS": 1,
        "ADAPTIVE_INTERVAL_WHEN_OPEN": False,
    })

    # NEW system: MAX_OPEN_POSITIONS=3, escalating +3%/position, 2h interval when position open
    NEW = dict(base_config)
    NEW.update({
        "MAX_OPEN_POSITIONS": 3,
        "ESCALATING_CONFIDENCE": True,
        "ESCALATION_STEP": 0.03,
        "ANALYSIS_INTERVAL_BARS": 1,
        "ADAPTIVE_INTERVAL_WHEN_OPEN": True,  # doubles to 2h when positions open
    })

    print("\n=== Running OLD system (MAX_OPEN_POSITIONS=1) ===")
    old_sys = SystemComparison(h1, OLD)
    old_res = old_sys.run()
    print(json.dumps(old_res, indent=2))

    print("\n=== Running NEW system (MAX_OPEN_POSITIONS=3 + escalating + 2h adaptive) ===")
    new_sys = SystemComparison(h1, NEW)
    new_res = new_sys.run()
    print(json.dumps(new_res, indent=2))

    comparison = {"old": old_res, "new": new_res,
                   "config_old": OLD, "config_new": NEW}
    out_path = PROJECT_ROOT / "scratch" / "compare_old_vs_new_results.json"
    with open(out_path, "w") as f:
        json.dump(comparison, f, indent=2)
    print(f"\nSaved -> {out_path}")

    # Print comparison table
    print("\n" + "=" * 78)
    print(" CLAW TRADE  —  OLD vs NEW  (24-Month Backtest, Mock AI, Deterministic)")
    print("=" * 78)
    rows = [
        ("ระบบ", "OLD (เดิม)", "NEW (ใหม่)"),
        ("MAX_OPEN_POSITIONS", OLD["MAX_OPEN_POSITIONS"], NEW["MAX_OPEN_POSITIONS"]),
        ("Escalating Confidence", "ไม่มี", f"+{int(NEW['ESCALATION_STEP']*100)}%/ตำแหน่ง"),
        ("Analysis Interval", "ทุก 1 ชม. เสมอ", "1 ชม. → 2 ชม. (เมื่อมี position)"),
        ("-"),
        ("ระยะเวลา (เดือน)", old_res["months"], new_res["months"]),
        ("Initial Balance", f"${old_res['initial_balance']:,.0f}", f"${new_res['initial_balance']:,.0f}"),
        ("Final Balance", f"${old_res['final_balance']:,.2f}", f"${new_res['final_balance']:,.2f}"),
        ("Net Profit", f"${old_res['net_profit']:,.2f}", f"${new_res['net_profit']:,.2f}"),
        ("Return %", f"{old_res['return_pct']:.2f}%", f"{new_res['return_pct']:.2f}%"),
        ("Total Trades", old_res["total_trades"], new_res["total_trades"]),
        ("  Buy / Sell", f"{old_res['buy_trades']} / {old_res['sell_trades']}", f"{new_res['buy_trades']} / {new_res['sell_trades']}"),
        ("  Win / Loss", f"{old_res['winning_trades']} / {old_res['losing_trades']}", f"{new_res['winning_trades']} / {new_res['losing_trades']}"),
        ("Win Rate", f"{old_res['win_rate']:.2f}%", f"{new_res['win_rate']:.2f}%"),
        ("Profit Factor", old_res["profit_factor"], new_res["profit_factor"]),
        ("Gross Profit", f"${old_res['gross_profit']:,.2f}", f"${new_res['gross_profit']:,.2f}"),
        ("Gross Loss", f"${old_res['gross_loss']:,.2f}", f"${new_res['gross_loss']:,.2f}"),
        ("Avg Profit/Trade", f"${old_res['avg_profit_per_trade']:,.2f}", f"${new_res['avg_profit_per_trade']:,.2f}"),
        ("Max Drawdown", f"${old_res['max_drawdown']:,.2f}", f"${new_res['max_drawdown']:,.2f}"),
        ("Max Drawdown %", f"{old_res['max_drawdown_pct']:.2f}%", f"{new_res['max_drawdown_pct']:.2f}%"),
        ("Sharpe Ratio", old_res["sharpe"], new_res["sharpe"]),
        ("Avg Trades/Month", old_res["avg_trades_per_month"], new_res["avg_trades_per_month"]),
    ]
    for r in rows:
        if r == ("-",):
            print("-" * 78); continue
        print(f" {r[0]:<22} | {str(r[1]):<26} | {str(r[2])}")
    print("=" * 78)


if __name__ == "__main__":
    main()
