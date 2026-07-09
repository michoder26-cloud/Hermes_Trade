"""Master Orchestrator - Coordinates all agents and trading execution"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import logging
from concurrent.futures import ThreadPoolExecutor
import time
import os

from config import Config, BacktestConfig
from data_handler import DataHandler
from agents import QuantAnalyst, NewsAnalyst, BullAgent, BearAgent, CEOAgent
from backtester import Backtester
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class MasterOrchestrator:
    """Master trading orchestrator - Coordinates the new hierarchical 5-Agent pipeline"""

    def __init__(self, mode: str = "BACKTEST"):
        self.mode = mode
        if mode == "BACKTEST":
            self.config = BacktestConfig
            os.environ["USE_MOCK_AI"] = "true"
        else:
            self.config = Config
            # Ensure live/paper trading respects environment variable
            if "USE_MOCK_AI" in os.environ and os.environ["USE_MOCK_AI"] == "true" and os.getenv("USE_MOCK_AI_LIVE", "false").lower() != "true":
                os.environ["USE_MOCK_AI"] = "false"

        # Initialize the new hierarchical 5-Agent group
        self.quant_analyst = QuantAnalyst()
        self.news_analyst = NewsAnalyst()
        self.bull_agent = BullAgent()
        self.bear_agent = BearAgent()
        self.ceo_agent = CEOAgent()

        if mode == "BACKTEST":
            # Initialize Backtester component
            self.backtester = Backtester(
                initial_balance=self.config.INITIAL_BALANCE,
                max_open_positions=self.config.MAX_OPEN_POSITIONS
            )

        # Data handler
        self.data_handler = DataHandler()

        # Initialize MT5 Connector (supports native + mt5linux Docker)
        # Lazy import to avoid connection errors when MT5 server isn't running
        from mt5_connector import MT5Connector
        self.mt5_connector = MT5Connector()

        # Market data
        self.market_data: Optional[pd.DataFrame] = None
        self.market_data_m15: Optional[pd.DataFrame] = None
        self.analysis_history: List[Dict] = []
        
        # Learning Memory (Stores lessons from past trades)
        self.learning_memory: List[str] = []
        self.trades_today = 0
        self.last_trade_date: Optional[str] = None

        self.open_positions: List[Dict] = []
        self.last_trade_timestamp: Optional[str] = None
        if self.mode in ("LIVE", "PAPER"):
            self._load_live_positions()
            self._load_live_state()

        logger.info(f"Hierarchical Orchestrator initialized in {mode} mode")

    def _load_live_positions(self):
        """Loads open live positions from live_positions.json AND syncs with MT5 real positions"""
        try:
            import json
            # Load saved positions from file
            saved_positions = []
            if os.path.exists("live_positions.json"):
                with open("live_positions.json", "r", encoding="utf-8") as f:
                    saved_positions = json.load(f)
                logger.info(f"💾 Loaded {len(saved_positions)} positions from live_positions.json")
            
            # Sync with MT5 real positions
            if self.mode in ("LIVE", "PAPER") and hasattr(self, 'mt5_connector'):
                try:
                    mt5 = self.mt5_connector._get_mt5()
                    if mt5:
                        real_positions = mt5.positions_get()
                        if real_positions:
                            saved_tickets = {p.get("ticket") for p in saved_positions}
                            for rp in real_positions:
                                if rp.ticket not in saved_tickets:
                                    # New position from MT5 not in our file
                                    saved_positions.append({
                                        "ticket": rp.ticket,
                                        "signal": "BUY" if rp.type == 0 else "SELL",
                                        "entry_price": rp.price_open,
                                        "stop_loss": rp.sl,
                                        "take_profit": rp.tp,
                                        "volume": rp.volume,
                                        "timestamp": str(rp.time) if hasattr(rp, 'time') else "",
                                        "trail_phase": "INITIAL",
                                        "trail_highest": rp.price_open if rp.type == 0 else 0,
                                        "trail_lowest": rp.price_open if rp.type == 1 else 999999,
                                        "original_sl_distance": abs(rp.price_open - rp.sl) if rp.sl > 0 else 10.0,
                                    })
                                    logger.info(f"🔄 Synced MT5 position #{rp.ticket} to live_positions")
                            logger.info(f"📊 MT5 has {len(real_positions)} real positions, tracking {len(saved_positions)} total")
                except Exception as e:
                    logger.warning(f"Could not sync MT5 positions: {e}")
            
            self.open_positions = saved_positions
        except Exception as e:
            logger.error(f"Failed to load live_positions: {e}")

    def _save_live_positions(self):
        """Saves current open live positions to live_positions.json"""
        try:
            import json
            with open("live_positions.json", "w", encoding="utf-8") as f:
                json.dump(self.open_positions, f, indent=2, default=str)
            logger.info(f"💾 Saved {len(self.open_positions)} active positions to live_positions.json")
        except Exception as e:
            logger.error(f"Failed to save live_positions.json: {e}")

    def _load_live_state(self):
        """Loads live state parameters from live_state.json to persist across restarts"""
        try:
            import json
            if os.path.exists("live_state.json"):
                with open("live_state.json", "r", encoding="utf-8") as f:
                    state = json.load(f)
                    self.trades_today = state.get("trades_today", 0)
                    self.last_trade_date = state.get("last_trade_date", None)
                    self.last_trade_timestamp = state.get("last_trade_timestamp", None)
                logger.info(f"💾 Loaded live state: trades_today={self.trades_today}, last_trade_date={self.last_trade_date}, last_trade_timestamp={self.last_trade_timestamp}")
        except Exception as e:
            logger.error(f"Failed to load live_state.json: {e}")

    def _save_live_state(self):
        """Saves current live state parameters to live_state.json"""
        try:
            import json
            state = {
                "trades_today": self.trades_today,
                "last_trade_date": self.last_trade_date,
                "last_trade_timestamp": self.last_trade_timestamp
            }
            with open("live_state.json", "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
            logger.info("💾 Saved live state to live_state.json")
        except Exception as e:
            logger.error(f"Failed to save live_state.json: {e}")

    def load_market_data(self, symbol: str = "GC=F", start: str = None, end: str = None, interval: str = None) -> pd.DataFrame:
        """Load and prepare market data with 30-day indicator warmup buffer"""
        logger.info(f"Loading market data with interval: {interval}...")
        fetch_start = start
        if start:
            try:
                fetch_start = (pd.to_datetime(start) - pd.Timedelta(days=30)).strftime("%Y-%m-%d")
            except Exception:
                fetch_start = start

        if not interval:
            interval = os.getenv("YFINANCE_INTERVAL", "5m")
        try:
            self.market_data = self.data_handler.prepare_for_analysis(symbol, fetch_start, end, interval=interval)
        except Exception as e:
            logger.warning(f"Failed to fetch {interval} data (likely Yahoo Finance 60-day limit): {e}. Falling back to 1h interval.")
            interval = "1h"
            self.market_data = self.data_handler.prepare_for_analysis(symbol, fetch_start, end, interval=interval)
        
        self.interval = interval
        
        # Calculate EMA 50, 200 & macro across the full warmup buffer
        self.market_data['ema_50'] = self.market_data['close'].ewm(span=50, adjust=False).mean()
        self.market_data['ema_200'] = self.market_data['close'].ewm(span=200, adjust=False).mean()
        self.market_data['ema_macro'] = self.market_data['close'].ewm(span=288, adjust=False).mean() # 12-day Daily Macro Trend Filter
        
        # Slice to requested start date
        if start and not self.market_data.empty:
            try:
                self.market_data = self.market_data.loc[start:]
            except Exception:
                pass
        
        logger.info(f"Loaded {len(self.market_data)} candles with technical extensions.")
        
        # Also load M15 data from MT5 CSV for multi-timeframe analysis
        try:
            m15_path = os.getenv("MT5_M15_PATH", "mt5_m15_data.csv")
            if os.path.exists(m15_path):
                m15_df = self.data_handler.load_mt5_csv(m15_path, start=start, end=end)
                if not m15_df.empty:
                    m15_df = self.data_handler.calculate_technical_indicators(m15_df)
                    self.market_data_m15 = m15_df
                    logger.info(f"Loaded {len(m15_df)} M15 candles for multi-timeframe analysis")
        except Exception as e:
            logger.warning(f"Could not load M15 data (non-fatal): {e}")
            self.market_data_m15 = None
        
        return self.market_data

    def _determine_regime(self, recent_data: pd.DataFrame) -> str:
        """Deterministically determine market regime in Python to protect winrate"""
        if len(recent_data) < 20:
            return "TRENDING"
            
        latest = recent_data.iloc[-1]
        
        # 1. Volatility check (using ATR percentile)
        atr_value = latest.get("atr", 2.0)
        atr_series = recent_data["atr"].dropna()
        if len(atr_series) > 10:
            atr_percentile = (atr_series < atr_value).mean()
            if atr_percentile > 0.80:
                return "HIGH_VOLATILITY"

        # 2. Liquidity / Volume check (only block if volume is extremely low)
        # Skip volume=0 (incomplete candle from yfinance)
        volume = latest.get("volume", 1000)
        if volume <= 0:
            volume = recent_data["volume"].tail(20).mean()  # Use average as fallback
        avg_volume = recent_data["volume"].tail(20).mean()
        if avg_volume > 0 and (volume / avg_volume) < 0.15:
            return "LOW_LIQUIDITY"

        # 3. Trending vs Ranging check (using EMA 50/200 distance and slope)
        ema_50 = latest.get("ema_50", latest["close"])
        ema_200 = latest.get("ema_200", latest["close"])
        ema_diff = abs(ema_50 - ema_200) / ema_200
        
        if ema_diff > 0.015:
            return "TRENDING"
        else:
            return "RANGING"

    def _detect_market_structure(self, df: pd.DataFrame) -> tuple:
        """Detect the most recent major structural Swing High and Swing Low."""
        highs = df['high'].values
        lows = df['low'].values
        
        swing_highs = []
        swing_lows = []
        
        # 5-bar fractal detection
        for i in range(2, len(df) - 2):
            if highs[i] > highs[i-1] and highs[i] > highs[i-2] and highs[i] > highs[i+1] and highs[i] > highs[i+2]:
                swing_highs.append((i, highs[i]))
            if lows[i] < lows[i-1] and lows[i] < lows[i-2] and lows[i] < lows[i+1] and lows[i] < lows[i+2]:
                swing_lows.append((i, lows[i]))
                
        if not swing_highs or not swing_lows:
            return df['high'].max(), df['low'].min()
            
        # Focus on the most recent structural swings (e.g., last 200 bars)
        recent_sh = [s for s in swing_highs if s[0] > len(df) - 200]
        recent_sl = [s for s in swing_lows if s[0] > len(df) - 200]
        
        if not recent_sh or not recent_sl:
            return df['high'].max(), df['low'].min()
            
        max_sh = max(recent_sh, key=lambda x: x[1])
        min_sl = min(recent_sl, key=lambda x: x[1])
        
        # We need to draw Left to Right. 
        # If Bullish (Low happened before High), anchor from Low to High.
        # If Bearish (High happened before Low), anchor from High to Low.
        # Returning absolute values is fine, we just need the levels.
        return max_sh[1], min_sl[1]

    def _calculate_fibonacci_levels(self, recent_data: pd.DataFrame) -> Dict[str, float]:
        """Calculate structural Fibonacci Retracement levels (Wick to Wick)"""
        if len(recent_data) < 50:
            return {}
            
        high, low = self._detect_market_structure(recent_data)
        diff = high - low
        
        if diff == 0:
            return {}
        
        return {
            "0.0% (High)": round(high, 2),
            "23.6%": round(high - 0.236 * diff, 2),
            "38.2%": round(high - 0.382 * diff, 2),
            "50.0%": round(high - 0.5 * diff, 2),
            "61.8%": round(high - 0.618 * diff, 2),
            "78.6%": round(high - 0.786 * diff, 2),
            "88.7%": round(high - 0.887 * diff, 2),
            "100.0% (Low)": round(low, 2)
        }

    def _calculate_fibonacci_circles(self, recent_data: pd.DataFrame, current_price: float) -> str:
        """Calculate Normalized Fibonacci Circles based on Market Structure (Swing High/Low)"""
        if len(recent_data) < 50:
            return "neutral"
            
        highs = recent_data['high'].values
        lows = recent_data['low'].values
        
        swing_highs = []
        swing_lows = []
        
        for i in range(2, len(recent_data) - 2):
            if highs[i] > highs[i-1] and highs[i] > highs[i-2] and highs[i] > highs[i+1] and highs[i] > highs[i+2]:
                swing_highs.append((i, highs[i]))
            if lows[i] < lows[i-1] and lows[i] < lows[i-2] and lows[i] < lows[i+1] and lows[i] < lows[i+2]:
                swing_lows.append((i, lows[i]))
                
        recent_sh = [s for s in swing_highs if s[0] > len(recent_data) - 200]
        recent_sl = [s for s in swing_lows if s[0] > len(recent_data) - 200]
        
        if not recent_sh or not recent_sl:
            return "neutral"
            
        max_sh = max(recent_sh, key=lambda x: x[1])
        min_sl = min(recent_sl, key=lambda x: x[1])
        
        i_high, high = max_sh
        i_low, low = min_sl
        i_current = len(recent_data) - 1
        
        delta_time = abs(i_high - i_low)
        delta_price = abs(high - low)
        
        if delta_time == 0 or delta_price == 0:
            return "neutral"
            
        # Determine center (anchor) - usually the older of the two swing points
        if i_low < i_high:
            # Bullish macro trend
            i_center = i_low
            p_center = low
        else:
            # Bearish macro trend
            i_center = i_high
            p_center = high
            
        # Calculate normalized distance of the current bar from the center
        dx_norm = (i_current - i_center) / delta_time
        dy_norm = (current_price - p_center) / delta_price
        d_current = (dx_norm**2 + dy_norm**2)**0.5
        
        # Base Distance (Radius 1.0) is the Euclidean distance between Swing High and Swing Low in normalized space
        # Since dx_norm between them is 1.0 and dy_norm is 1.0, D = sqrt(1^2 + 1^2) = 1.414
        D = 1.41421356
        
        # Current relative radius
        r_current = d_current / D
        
        # Check intersections with key Fibo Circle radii (margin of error +/- 0.05)
        margin = 0.05
        if abs(r_current - 0.382) < margin or abs(r_current - 0.618) < margin:
            return "fibo_circle_golden"
        elif abs(r_current - 0.786) < margin or abs(r_current - 0.887) < margin:
            return "fibo_circle_reversal"
        elif abs(r_current - 1.0) < margin or abs(r_current - 1.618) < margin:
            return "fibo_circle_extreme"
            
        return "neutral"

    def is_golden_hour(self, current_time: datetime) -> bool:
        """24/7 Trading — No time restrictions"""
        return True

    def analyze_at_timestamp(self, timestamp: pd.Timestamp, row: pd.Series) -> Dict:
        """Runs the complete hierarchical 5-Agent pipeline at a given timestamp"""
        # 🛡️ Always check stop levels for open positions first in backtest mode
        closed_trades = []
        if self.mode != "LIVE" and hasattr(self, 'backtester') and self.backtester.open_positions:
            closed_trades = self.backtester.check_stop_levels(
                timestamp=str(timestamp),
                current_price=row['close'],
                high_price=row.get('high', row['close']),
                low_price=row.get('low', row['close'])
            )
            if closed_trades:
                for trade in closed_trades:
                    outcome = "WIN" if trade.get("profit_loss", 0) > 0 else "LOSS"
                    pnl = trade.get("profit_loss", 0)
                    lesson = f"Trade closed at {timestamp} with {outcome} (${pnl:.2f}). "
                    if outcome == "LOSS":
                        lesson += f"Strategy failed to hold support/resistance at {trade.get('entry_price')}. Be more conservative with conviction in similar regimes."
                    else:
                        lesson += f"Strategy successful at {trade.get('entry_price')}. Maintain conviction in this regime."
                    self.learning_memory.append(lesson)
                    logger.info(f"   🧠 New Lesson Learned: {lesson}")

        # Multi-Timeframe Integration:
        # daily_data: 1200 candles (approx. 50 trading days) to determine macro trend, regime, and Fibo structures
        daily_data = self.market_data[:timestamp].tail(1200)
        # hourly_data: 50 candles to determine near-term context (RSI, MACD confirmations)
        hourly_data = self.market_data[:timestamp].tail(50)
        
        market_context = self.data_handler.format_market_context(hourly_data, n_candles=10)
        
        # Determine regime and fibonacci levels on the DAILY macro scale (50 days)
        regime = self._determine_regime(daily_data)
        fib_levels = self._calculate_fibonacci_levels(daily_data)
        
        current_date_str = str(timestamp)[:10]
        # 🛡️ Daily reset: clear trades_today at midnight
        if self.last_trade_date != current_date_str:
            self.trades_today = 0
            self.last_trade_date = current_date_str
            logger.info(f"   🆕 New trading day! Reset trades_today to 0")

        # 🛡️ Boss Filter 2: Check Golden Hour Filter (UTC)
        check_time = timestamp
        if self.mode == "LIVE":
            check_time = datetime.utcnow()
        if not self.is_golden_hour(check_time):
            logger.info(f"   ➜ Sniper Engine: Outside Golden Hours (Hour: {check_time.hour} UTC). Standing aside.")
            # Try M15 as fallback when outside H1 golden hours
            if self.market_data_m15 is not None:
                try:
                    m15_result = self._try_m15_trade(timestamp, row)
                    if m15_result and m15_result.get("trade_executed"):
                        return m15_result
                except Exception as e:
                    logger.warning(f"M15 trade attempt failed: {e}")
            return {"status": "SKIPPED", "reason": "OUTSIDE_GOLDEN_HOURS"}

        # 🛡️ Boss Filter 3: Check Cool-down period (Min 60 minutes between trades in LIVE mode to prevent immediate overtrading)
        if self.mode == "LIVE" and self.last_trade_timestamp:
            try:
                last_time = pd.to_datetime(self.last_trade_timestamp)
                time_diff = (datetime.now() - last_time).total_seconds() / 60.0
                if time_diff < 60.0:
                    logger.info(f"   ➜ Sniper Engine: Cool-down active. Last trade activity was {time_diff:.1f} minutes ago (Min: 60 mins). Standing aside.")
                    return {"status": "SKIPPED", "reason": "COOL_DOWN_ACTIVE"}
            except Exception as e:
                logger.error(f"Error in cool-down check: {e}")

        analysis_record = {
            "timestamp": str(timestamp),
            "price": row['close'],
            "regime": regime,
            "agents_analysis": {}
        }

        logger.info(f"\n{'='*60}")
        logger.info(f"📅 Analysis Time: {timestamp} | Regime: {regime}")
        logger.info(f"💰 Current Price: {row['close']:.2f}")

        # 🛡️ RULE 1: Block trades instantly in low liquidity market regimes to safeguard winrate (allow volatility for day trading)
        if regime in ["LOW_LIQUIDITY"]:
            logger.info(f"   ➜ Python Signal Engine blocked trade due to Regime: {regime}")
            analysis_record["trade_executed"] = False
            self.analysis_history.append(analysis_record)
            # Try M15 as fallback when H1 is blocked by LOW_LIQUIDITY
            if self.market_data_m15 is not None:
                try:
                    m15_result = self._try_m15_trade(timestamp, row)
                    if m15_result and m15_result.get("trade_executed"):
                        return m15_result
                except Exception as e:
                    logger.warning(f"M15 trade attempt failed: {e}")
            return analysis_record

        # 🛡️ RULE 2: Block trade if daily limit reached (Expanded for Aggressive Growth)
        max_trades = getattr(self.config, "MAX_DAILY_TRADES", 10)
        if self.trades_today >= max_trades:
            logger.info(f"   ➜ Python Signal Engine blocked trade: Daily Trade Limit ({max_trades}) reached!")
            analysis_record["trade_executed"] = False
            self.analysis_history.append(analysis_record)
            return analysis_record

        # Calculate MACD Crossover state on 5M intraday data over the latest 2 candles for lightning-fast timing trigger
        macd_cross = "neutral"
        if len(daily_data) >= 4:
            # Scan back only 2 candles to catch a fresh high-probability crossover without chasing
            for i in range(-1, -3, -1):
                prev_macd = daily_data["macd"].iloc[i-1]
                prev_signal = daily_data["macd_signal"].iloc[i-1]
                curr_macd = daily_data["macd"].iloc[i]
                curr_signal = daily_data["macd_signal"].iloc[i]
                
                if prev_macd <= prev_signal and curr_macd > curr_signal:
                    macd_cross = "bullish_cross"
                    break
                elif prev_macd >= prev_signal and curr_macd < curr_signal:
                    macd_cross = "bearish_cross"
                    break

        # Calculate Fibonacci zone relative to DAILY macro structure
        close = row["close"]
        high = fib_levels.get("0.0% (High)", close)
        low = fib_levels.get("100.0% (Low)", close)
        diff = high - low
        fibo_zone = "neutral"
        if diff > 0:
            pct = (high - close) / diff
            if 0.236 <= pct <= 0.382:
                fibo_zone = "equilibrium"
                logger.info(f"   ➜ Daily Fibo Zone: Equilibrium (23.6%-38.2%)")
            elif 0.50 <= pct <= 0.618:
                fibo_zone = "discount_premium"
                logger.info(f"   ➜ Daily Fibo Zone: Discount/Premium Pool (50%-61.8%)")
            elif 0.786 <= pct <= 0.887:
                fibo_zone = "all_in_market_maker"
                logger.info(f"   ➜ Daily Fibo Zone: 🚨 Market Maker All-In Zone (78.6%-88.7%)!")

        fibo_circle_zone = self._calculate_fibonacci_circles(daily_data, close)
        if fibo_circle_zone != "neutral":
            logger.info(f"   ⭕ Fibo Circle Zone: Hitting Reversal Arc ({fibo_circle_zone})")

        # Calculate daily parameters up to the current hour (Wick Fill Theory)
        current_day_bars = daily_data[daily_data.index.normalize() == timestamp.normalize()]
        if not current_day_bars.empty:
            d1_open = current_day_bars['open'].iloc[0]
            d1_high = current_day_bars['high'].max()
            d1_low = current_day_bars['low'].min()
            d1_close = row['close']
        else:
            d1_open = row['open']
            d1_high = row['high']
            d1_low = row['low']
            d1_close = row['close']

        # Wicks calculation
        if d1_close >= d1_open:
            d1_upper_wick = d1_high - d1_close
            d1_lower_wick = d1_open - d1_low
        else:
            d1_upper_wick = d1_high - d1_open
            d1_lower_wick = d1_close - d1_low

        # Structure-Based S/R Detection: Find Swing Points tested >= 2 times
        sr_lookback = daily_data.iloc[:-1].tail(60)  # 60 bars lookback for structure
        if len(sr_lookback) >= 5:
            tolerance = row['close'] * 0.003  # 0.3% tolerance for level clustering
            # Find swing lows (support candidates)
            swing_lows = []
            for i in range(2, len(sr_lookback) - 2):
                if (sr_lookback['low'].iloc[i] <= sr_lookback['low'].iloc[i-1] and
                    sr_lookback['low'].iloc[i] <= sr_lookback['low'].iloc[i-2] and
                    sr_lookback['low'].iloc[i] <= sr_lookback['low'].iloc[i+1] and
                    sr_lookback['low'].iloc[i] <= sr_lookback['low'].iloc[i+2]):
                    swing_lows.append(sr_lookback['low'].iloc[i])
            # Find swing highs (resistance candidates)
            swing_highs = []
            for i in range(2, len(sr_lookback) - 2):
                if (sr_lookback['high'].iloc[i] >= sr_lookback['high'].iloc[i-1] and
                    sr_lookback['high'].iloc[i] >= sr_lookback['high'].iloc[i-2] and
                    sr_lookback['high'].iloc[i] >= sr_lookback['high'].iloc[i+1] and
                    sr_lookback['high'].iloc[i] >= sr_lookback['high'].iloc[i+2]):
                    swing_highs.append(sr_lookback['high'].iloc[i])
            # Find key support: levels tested >= 2 times, closest below current price
            support_levels = []
            for lvl in swing_lows:
                tests = sum(1 for s in swing_lows if abs(s - lvl) <= tolerance)
                if tests >= 2 and lvl < row['close']:
                    support_levels.append(lvl)
            local_support = max(support_levels) if support_levels else sr_lookback['low'].min()
            # Find key resistance: levels tested >= 2 times, closest above current price
            resistance_levels = []
            for lvl in swing_highs:
                tests = sum(1 for s in swing_highs if abs(s - lvl) <= tolerance)
                if tests >= 2 and lvl > row['close']:
                    resistance_levels.append(lvl)
            local_resistance = min(resistance_levels) if resistance_levels else sr_lookback['high'].max()
        else:
            local_support = row['low']
            local_resistance = row['high']

        # Collect metrics for Quant Analyst
        indicators = {
            "close": row["close"],
            "open": row["open"],
            "rsi": row.get("rsi", 50.0),
            "macd": row.get("macd", 0.0),
            "macd_signal": row.get("macd_signal", 0.0),
            "macd_cross": macd_cross,
            "fibo_zone": fibo_zone,
            "fibo_circle_zone": fibo_circle_zone,
            "ema_5": row.get("ema_5", row["close"]),
            "sma_36": row.get("sma_36", row["close"]),
            "bb_upper": row.get("bb_upper", row["close"]),
            "bb_lower": row.get("bb_lower", row["close"]),
            "ema_50": row.get("ema_50", row["close"]),
            "ema_200": row.get("ema_200", row["close"]), # Intraday EMA 200
            "ema_macro": row.get("ema_macro", row["close"]), # Daily Macro Trend
            "fib_levels": fib_levels,
            "hour": timestamp.hour,
            "d1_upper_wick": d1_upper_wick,
            "d1_lower_wick": d1_lower_wick,
            "local_support": local_support,
            "local_resistance": local_resistance
        }

        # ⚡ Parallel Execution Stage 1: Primary Analysis
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_quant = executor.submit(self.quant_analyst.analyze, market_context, indicators)
            future_news = executor.submit(self.news_analyst.analyze)
            
            quant_res = future_quant.result()
            news_res = future_news.result()

        # ⚡ Parallel Execution Stage 2: Advocates Analysis
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_bull = executor.submit(self.bull_agent.advocate, quant_res, news_res)
            future_bear = executor.submit(self.bear_agent.advocate, quant_res, news_res)
            
            bull_res = future_bull.result()
            bear_res = future_bear.result()

        # 5. Supreme Decision Maker: Unbiased CEO
        logger.info("👔 CEO Agent balancing arguments and finalizing decision...")
        # Prepare cases as dictionaries for CEO Agent compatibility
        # 5. Supreme Decision Maker: Unbiased CEO
        logger.info("👔 CEO Agent balancing arguments and finalizing decision...")
        # Prepare cases as dictionaries for CEO Agent compatibility
        bull_case = {"conviction_score": bull_res.confidence, "reasoning": bull_res.reasoning}
        bear_case = {"conviction_score": bear_res.confidence, "reasoning": bear_res.reasoning}
        
        # 🧠 FEEDBACK LOOP: Incorporate past lessons
        ceo_res = self.ceo_agent.decide(quant_res, news_res, bull_case, bear_case, regime, self.learning_memory)
        
        decision = ceo_res.get("decision", "NO_TRADE")
        confidence = ceo_res.get("confidence", 0.5)
        reasoning = ceo_res.get("reasoning", "")
        
        logger.info(f"   ➜ CEO Decision: {decision} | Confidence: {confidence:.2f}")
        logger.info(f"   ➜ CEO Reasoning: {reasoning}")

        analysis_record["agents_analysis"] = {
            "quant": quant_res,
            "news": news_res,
            "bull": bull_case,
            "bear": bear_case,
            "ceo": ceo_res
        }

        # Validate minimum decision confidence (85% threshold for SMC setups)
        if decision in ["BUY", "SELL"] and confidence >= 0.85:
            # 🛑 Check max CONCURRENT open positions limit
            max_positions = getattr(self.config, "MAX_OPEN_POSITIONS", 1)
            if len(self.open_positions) >= max_positions:
                logger.info(f"   🛑 Blocked: Max concurrent positions reached ({len(self.open_positions)}/{max_positions})")
                analysis_record["trade_executed"] = False
                self.analysis_history.append(analysis_record)
                return analysis_record
            
            # 📈 Escalating confidence: each trade today requires +3% more confidence than the last
            # Uses trades_today (counts ALL trades opened today, including closed ones)
            # Resets daily at midnight
            # Trade 1: 0.85, Trade 2: 0.88, Trade 3: 0.91, Trade 4: 0.94, etc.
            if self.trades_today > 0:
                required_confidence = 0.85 + (self.trades_today * 0.03)
                if confidence < required_confidence:
                    logger.info(f"   🛑 Blocked: Need {required_confidence:.2f} confidence for trade #{self.trades_today+1} today (got {confidence:.2f})")
                    analysis_record["trade_executed"] = False
                    self.analysis_history.append(analysis_record)
                    return analysis_record
                logger.info(f"   ✅ Escalating confidence passed: trade #{self.trades_today+1} today, required {required_confidence:.2f}, got {confidence:.2f}")
            # Determine precise execution price for SL/TP calculations (Ask for BUY, Bid for SELL in live trading)
            execution_price = row['close']
            if self.mode == "LIVE":
                prices = self.mt5_connector.get_price()
                if prices:
                    execution_price = prices["ask"] if decision == "BUY" else prices["bid"]
                    logger.info(f"   🎯 LIVE MODE: Using live execution price ${execution_price:.2f} (Ask/Bid) instead of candle close ${row['close']:.2f}")

            # ATR-Based Dynamic SL (Anti-SL Hunt Upgrade)
            rr = getattr(self.config, "RISK_REWARD_RATIO", 2.0)
            atr_period = getattr(self.config, "ATR_PERIOD", 5)
            atr_multiplier = getattr(self.config, "ATR_SL_MULTIPLIER", 1.0)

            # Calculate ATR from recent daily data
            atr_data = daily_data.tail(atr_period + 1)
            if len(atr_data) >= 2:
                tr_values = []
                for i in range(1, len(atr_data)):
                    h = atr_data['high'].iloc[i]
                    l = atr_data['low'].iloc[i]
                    pc = atr_data['close'].iloc[i-1]
                    tr = max(h - l, abs(h - pc), abs(l - pc))
                    tr_values.append(tr)
                atr_value = sum(tr_values[-atr_period:]) / min(len(tr_values), atr_period)
            else:
                atr_value = 20.0  # Fallback

            if os.getenv("USE_ATR_SL", "true").lower() == "true":
                min_sl = getattr(self.config, "MIN_SL_USD", 5.0)
                sl_distance = max(atr_value * atr_multiplier, min_sl)  # Minimum USD SL from config
                tp_distance = sl_distance * rr

                # Adjust SL to sit behind structure level (capped at 2x ATR to prevent oversized SL)
                if decision == "BUY":
                    structure_sl = local_support - 2.0  # 2 USD below key support
                    raw_sl = execution_price - sl_distance
                    sl_price = min(raw_sl, structure_sl) if structure_sl < execution_price else raw_sl
                    sl_distance = min(execution_price - sl_price, atr_value * atr_multiplier * 2)  # Cap at 2x ATR
                    sl_price = execution_price - sl_distance
                    tp_distance = sl_distance * rr
                    tp_price = execution_price + tp_distance
                else:
                    structure_sl = local_resistance + 2.0  # 2 USD above key resistance
                    raw_sl = execution_price + sl_distance
                    sl_price = max(raw_sl, structure_sl) if structure_sl > execution_price else raw_sl
                    sl_distance = min(sl_price - execution_price, atr_value * atr_multiplier * 2)  # Cap at 2x ATR
                    sl_price = execution_price + sl_distance
                    tp_distance = sl_distance * rr
                    tp_price = execution_price - tp_distance

                logger.info(f"   🎯 ATR-SL [ATR({atr_period})={atr_value:.2f}]: SL={sl_distance:.2f} / TP={tp_distance:.2f} (1:{rr} R:R)")
            else:
                sl_distance = getattr(self.config, "FIXED_SL_USD", 10.0)
                tp_distance = sl_distance * rr
                if decision == "BUY":
                    sl_price = execution_price - sl_distance
                    tp_price = execution_price + tp_distance
                else:
                    sl_price = execution_price + sl_distance
                    tp_price = execution_price - tp_distance
                logger.info(f"   🎯 FIXED-SL: SL={sl_distance:.2f} / TP={tp_distance:.2f} (1:{rr} R:R)")

            # Check for specific SMC / Fibo Circle Overrides
            reasoning = ceo_res.get("reasoning", "")
            is_tight_sl = "[TIGHT_SL=True]" in reasoning
            
            if is_tight_sl:
                # Override SL to a very tight invalidation (e.g., 3.0 USD)
                sl_distance = 3.0
                if decision == "BUY":
                    sl_price = execution_price - sl_distance
                    tp_price = execution_price + (sl_distance * 10) # 1:10 RR for All-In Zones
                else:
                    sl_price = execution_price + sl_distance
                    tp_price = execution_price - (sl_distance * 10)
                logger.info(f"   🔪 TIGHT SL OVERRIDE: SL={sl_distance:.2f} / TP={(sl_distance * 10):.2f} (1:10 R:R)")

            # Dynamic Risk-Based Position Sizing (Money Management)
            contract_size = 100.0  # Standard MT5 Gold Contract Size
            
            if self.mode in ("LIVE", "PAPER"):
                acc_info = self.mt5_connector.get_account_info()
                balance = acc_info['balance'] if acc_info is not None else 10000.0
                # 🛡️ Drawdown Guard for LIVE/PAPER: use MT5 equity vs balance
                current_dd = 0.0
                if acc_info is not None and 'equity' in acc_info:
                    equity = acc_info['equity']
                    if equity < balance:
                        current_dd = (balance - equity) / balance
            else:
                balance = self.backtester.current_balance
                # 🛡️ Drawdown Guard: ลด risk อัตโนมัติเมื่อพอร์ตติดลบ
                current_dd = 0.0
                if hasattr(self.backtester, 'equity_curve') and len(self.backtester.equity_curve) > 0:
                    peak = max(self.backtester.equity_curve)
                    current_dd = (peak - balance) / peak if peak > 0 else 0.0
            
            risk_percent = getattr(self.config, "POSITION_SIZE_PERCENT", 17.0)
            if current_dd > 0.50:
                risk_percent = min(risk_percent, 5.0)
                logger.info(f"   🛡️ DD > 50%: Reducing risk to {risk_percent}%")
            elif current_dd > 0.30:
                risk_percent = min(risk_percent, 10.0)
                logger.info(f"   🛡️ DD > 30%: Reducing risk to {risk_percent}%")
            
            risk_amount = balance * (risk_percent / 100.0)
            computed_lot = risk_amount / (sl_distance * contract_size)
            lot_size = max(0.01, round(computed_lot, 2))
            
            # Dynamic lot sizing — no hard cap, compounding เต็มที่
            # Aggressive Scaling: Triple lot size if CEO is extremely confident OR if OVERRIDE_LOT_MULTIPLIER is present
            ceo_confidence = ceo_res.get("confidence", 0.85)
            if "[OVERRIDE_LOT_MULTIPLIER=3.0]" in reasoning:
                lot_size *= 3.0
                logger.info(f"   🔥 FIBO CIRCLE ALL-IN OVERRIDE DETECTED: Scaling Lot Size to {lot_size:.2f} (3x Risk!)")
            elif ceo_confidence >= 0.95:
                lot_size *= 3.0  # Triple power
                logger.info(f"   🔥 ULTRA CONVICTION DETECTED ({ceo_confidence*100:.0f}%): Scaling Lot Size to {lot_size:.2f} (3x)")
            elif ceo_confidence >= 0.90:
                lot_size *= 2.0  # Double power
                logger.info(f"   ⚡ HIGH CONVICTION DETECTED ({ceo_confidence*100:.0f}%): Scaling Lot Size to {lot_size:.2f} (2x)")

            actual_risk_usd = sl_distance * lot_size * contract_size
            logger.info(f"   ➜ Executing {decision} | Sizing: {lot_size:.2f} | Risk per trade: ${actual_risk_usd:.2f} ({actual_risk_usd/balance*100:.1f}%) | SL: {sl_price:.2f} | TP: {tp_price:.2f}")
            
            if self.mode in ("LIVE", "PAPER"):
                logger.info(f"   ⚡ {self.mode} MODE: Executing trade via MT5: {decision} {lot_size:.2f} Lot")
                # Execute trade directly via MT5 connector
                result = self.mt5_connector.execute_market_order(
                    signal=decision,
                    volume=lot_size,
                    stop_loss=sl_price,
                    take_profit=tp_price
                )
                trade_executed = result is not None
                if trade_executed:
                    ticket = result.get('ticket', 'N/A')
                    logger.info(f"   ✅ Trade executed successfully on MT5! Ticket: {ticket}")
                    # Add to open_positions so trailing stop can track it
                    self.open_positions.append({
                        "ticket": ticket,
                        "signal": decision,
                        "entry_price": row['close'],
                        "stop_loss": sl_price,
                        "take_profit": tp_price,
                        "volume": lot_size,
                        "timestamp": str(timestamp),
                        "trail_phase": "INITIAL",
                        "trail_highest": row['close'] if decision == "BUY" else 0,
                        "trail_lowest": row['close'] if decision == "SELL" else 999999,
                        "original_sl_distance": sl_distance,
                    })
                    self._save_live_positions()
                else:
                    logger.error(f"   ❌ Trade execution failed on MT5!")
            else:
                # Determine adaptive trailing stop parameters based on market regime
                t_trigger = 0.0
                t_lock = 0.0
                use_trailing_stop_env = os.getenv("USE_TRAILING_STOP", "false").lower()
                if use_trailing_stop_env == "adaptive":
                    if regime in ["RANGING", "HIGH_VOLATILITY"]:
                        t_trigger = 10.0
                        t_lock = 6.0
                    else:
                        # Disable trailing stop during TRENDING to let profit run to TP without getting cut early
                        t_trigger = 0.0
                        t_lock = 0.0

                trade_executed = self.backtester.execute_trade(
                    timestamp=str(timestamp),
                    price=row['close'],
                    signal=decision,
                    position_size=lot_size,
                    stop_loss=sl_price,
                    take_profit=tp_price,
                    trailing_trigger=t_trigger,
                    trailing_lock=t_lock,
                    original_sl_distance=sl_distance
                )
            analysis_record["trade_executed"] = trade_executed
            if trade_executed:
                self.trades_today += 1
                if self.mode == "LIVE":
                    self.last_trade_timestamp = str(datetime.now())
                    self._save_live_state()
        else:
            logger.info("   ➜ Skipping: NO_TRADE or Low Confidence")
            analysis_record["trade_executed"] = False

        self.analysis_history.append(analysis_record)
        if self.mode == "LIVE":
            try:
                import json
                with open("trade_history_log.json", "w", encoding="utf-8") as f:
                    json.dump(self.analysis_history, f, indent=2, default=str)
            except Exception as e:
                logger.error(f"Failed to persist trade_history_log.json: {e}")
        
        # If H1 didn't execute a trade, try M15 as secondary timeframe
        if not analysis_record.get("trade_executed", False) and self.market_data_m15 is not None:
            try:
                m15_result = self._try_m15_trade(timestamp, row)
                if m15_result and m15_result.get("trade_executed"):
                    return m15_result
            except Exception as e:
                logger.warning(f"M15 trade attempt failed: {e}")
        
        return analysis_record

    def _try_m15_trade(self, timestamp: pd.Timestamp, row: pd.Series) -> Optional[Dict]:
        """Try to find a trade on M15 timeframe when H1 has no signal"""
        if self.market_data_m15 is None or self.market_data_m15.empty:
            return None
        
        # Find the nearest M15 candle to this timestamp
        # Handle timezone mismatch: M15 data is tz-naive, H1 timestamp may have tz
        ts_naive = timestamp.tz_localize(None) if hasattr(timestamp, 'tz') and timestamp.tz else timestamp
        m15_idx = self.market_data_m15.index.get_indexer([ts_naive], method='nearest')[0]
        if m15_idx < 0 or m15_idx >= len(self.market_data_m15):
            return None
        
        m15_ts = self.market_data_m15.index[m15_idx]
        m15_row = self.market_data_m15.iloc[m15_idx]
        
        # M15 candle found via nearest match — proceed with analysis
        
        logger.info(f"\n{'='*60}")
        logger.info(f"📅 M15 Analysis: {m15_ts} | Price: {m15_row['close']:.2f}")
        
        # Run the same analysis pipeline on M15 data
        daily_data = self.market_data_m15[:m15_ts].tail(1200)
        hourly_data = self.market_data_m15[:m15_ts].tail(50)
        
        regime = self._determine_regime(daily_data)
        fib_levels = self._calculate_fibonacci_levels(daily_data)
        
        # Block LOW_LIQUIDITY
        if regime in ["LOW_LIQUIDITY"]:
            logger.info(f"   ➜ M15 blocked: Regime {regime}")
            return None
        
        # Build indicators dict for M15 quant analysis
        # Calculate fibo zone for M15
        m15_close = m15_row['close']
        m15_high = fib_levels.get("0.0% (High)", m15_close)
        m15_low = fib_levels.get("100.0% (Low)", m15_close)
        m15_diff = m15_high - m15_low
        m15_fibo_zone = "neutral"
        if m15_diff > 0:
            m15_pct = (m15_high - m15_close) / m15_diff
            if m15_pct <= 0.236:
                m15_fibo_zone = "premium"
            elif m15_pct <= 0.382:
                m15_fibo_zone = "equilibrium"
            elif m15_pct <= 0.618:
                m15_fibo_zone = "discount_premium"
            elif m15_pct <= 0.786:
                m15_fibo_zone = "all_in_market_maker"
            else:
                m15_fibo_zone = "deep_discount"
        
        # Calculate fibo circle zone for M15
        m15_fibo_circle_zone = self._calculate_fibonacci_circles(daily_data, m15_close)
        
        m15_indicators = {
            "close": m15_close,
            "high": m15_row['high'],
            "low": m15_row['low'],
            "open": m15_row['open'],
            "volume": m15_row.get('volume', 0),
            "rsi_value": m15_row.get('rsi', 50.0),
            "macd": m15_row.get('macd', 0.0),
            "macd_signal": m15_row.get('macd_signal', 0.0),
            "macd_hist": m15_row.get('macd_hist', 0.0),
            "macd_cross": "neutral",
            "ema_50": m15_row.get('ema_50', m15_close),
            "ema_200": m15_row.get('ema_200', m15_close),
            "bb_upper": m15_row.get('bb_upper', m15_close),
            "bb_lower": m15_row.get('bb_lower', m15_close),
            "atr": m15_row.get('atr', 20.0),
            "fibo_zone": m15_fibo_zone,
            "fibo_circle_zone": m15_fibo_circle_zone,
            "regime": regime,
            "d1_upper_wick": 0.0,
            "d1_lower_wick": 0.0,
        }
        m15_context = self.data_handler.format_market_context(hourly_data, n_candles=10)
        
        quant_res = self.quant_analyst.analyze(m15_context, m15_indicators)
        news_res = self.news_analyst.analyze(m15_row['close'])
        bull_res = self.bull_agent.advocate(quant_res, news_res)
        bear_res = self.bear_agent.advocate(quant_res, news_res)
        bull_case = {"conviction_score": bull_res.confidence, "reasoning": bull_res.reasoning}
        bear_case = {"conviction_score": bear_res.confidence, "reasoning": bear_res.reasoning}
        ceo_res = self.ceo_agent.decide(
            quant_res, news_res, bull_case, bear_case, regime, self.learning_memory
        )
        
        decision = ceo_res.get("decision", "NO_TRADE")
        confidence = ceo_res.get("confidence", 0.0)
        reasoning = ceo_res.get("reasoning", "")
        
        logger.info(f"   ➜ M15 CEO Decision: {decision} | Confidence: {confidence:.2f}")
        
        # CEO confidence for M15: lower threshold (75%+) since M15 signals are faster
        # Also try simpler mean reversion strategy for M15 if CEO says no
        if decision in ["BUY", "SELL"] and confidence >= 0.75:
            pass  # Use CEO decision
        elif confidence < 0.75:
            # M15 mean reversion: RSI < 30 = oversold buy, RSI > 70 = overbought sell
            rsi_val = m15_row.get('rsi', 50.0)
            if rsi_val < 30 and regime != "TRENDING":
                decision = "BUY"
                confidence = 0.85
                logger.info(f"   ➜ M15 Mean Reversion BUY: RSI {rsi_val:.1f} < 30 (oversold)")
            elif rsi_val > 70 and regime != "TRENDING":
                decision = "SELL"
                confidence = 0.85
                logger.info(f"   ➜ M15 Mean Reversion SELL: RSI {rsi_val:.1f} > 70 (overbought)")
        
        if decision in ["BUY", "SELL"] and confidence >= 0.75:
            logger.info(f"   ✅ M15 TRADE SIGNAL: {decision} @ {m15_row['close']:.2f} (Conf: {confidence:.2%})")
            
            # Execute trade on H1 backtester (same account)
            rr = getattr(self.config, "RISK_REWARD_RATIO", 2.0)
            atr_value = m15_row.get('atr', 20.0)
            sl_distance = max(atr_value * 1.0, 5.0)
            tp_distance = sl_distance * rr
            
            if decision == "BUY":
                sl_price = m15_row['close'] - sl_distance
                tp_price = m15_row['close'] + tp_distance
            else:
                sl_price = m15_row['close'] + sl_distance
                tp_price = m15_row['close'] - tp_distance
            
            if self.mode in ("LIVE", "PAPER"):
                acc_info = self.mt5_connector.get_account_info()
                balance = acc_info['balance'] if acc_info is not None else 10000.0
                current_dd = 0.0
            else:
                balance = self.backtester.current_balance
                current_dd = 0.0
                if hasattr(self.backtester, 'equity_curve') and len(self.backtester.equity_curve) > 0:
                    peak = max(self.backtester.equity_curve)
                    current_dd = (peak - balance) / peak if peak > 0 else 0.0
            
            contract_size = 100.0  # Standard MT5 Gold Contract Size
            risk_percent = getattr(self.config, "POSITION_SIZE_PERCENT", 17.0)
            if current_dd > 0.50:
                risk_percent = min(risk_percent, 5.0)
                logger.info(f"   🛡️ M15 DD > 50%: Reducing risk to {risk_percent}%")
            elif current_dd > 0.30:
                risk_percent = min(risk_percent, 10.0)
                logger.info(f"   🛡️ M15 DD > 30%: Reducing risk to {risk_percent}%")
            
            risk_amount = balance * (risk_percent / 100.0)
            computed_lot = risk_amount / (sl_distance * contract_size)
            lot_size = max(0.01, round(computed_lot, 2))
            
            actual_risk_usd = sl_distance * lot_size * contract_size
            logger.info(f"   ➜ M15 Executing {decision} | Size: {lot_size:.2f} | Risk: ${actual_risk_usd:.2f} | SL: {sl_price:.2f} | TP: {tp_price:.2f}")
            
            if self.mode in ("LIVE", "PAPER"):
                result = self.mt5_connector.execute_market_order(
                    signal=decision,
                    volume=lot_size,
                    stop_loss=sl_price,
                    take_profit=tp_price
                )
                trade_executed = result is not None
                if trade_executed:
                    ticket = result.get('ticket', 'N/A')
                    logger.info(f"   ✅ M15 Trade executed on MT5! Ticket: {ticket}")
                    # Add to open_positions so trailing stop can track it
                    self.open_positions.append({
                        "ticket": ticket,
                        "signal": decision,
                        "entry_price": m15_row['close'],
                        "stop_loss": sl_price,
                        "take_profit": tp_price,
                        "volume": lot_size,
                        "timestamp": str(m15_ts),
                        "trail_phase": "INITIAL",
                        "trail_highest": m15_row['close'] if decision == "BUY" else 0,
                        "trail_lowest": m15_row['close'] if decision == "SELL" else 999999,
                        "original_sl_distance": sl_distance,
                    })
                    self._save_live_positions()
                else:
                    logger.error(f"   ❌ M15 Trade execution failed on MT5!")
            else:
                trade_executed = self.backtester.execute_trade(
                    timestamp=str(m15_ts),
                    price=m15_row['close'],
                    signal=decision,
                    position_size=lot_size,
                    stop_loss=sl_price,
                    take_profit=tp_price,
                    trailing_trigger=0.0,
                    trailing_lock=0.0,
                    original_sl_distance=sl_distance
                )
            
            if trade_executed:
                self.trades_today += 1
                lesson = f"M15 Trade at {m15_ts}: {decision} @ {m15_row['close']:.2f} (Conf: {confidence:.2%})"
                self.learning_memory.append(lesson)
                return {"trade_executed": True, "timeframe": "M15", "decision": decision}
        
        return None

    def run_backtest(self, sample_every_n: int = 24) -> str:
        """Run complete backtest using the new 5-Agent Pipeline
        Iterates EVERY candle for stop-level checks, but only runs AI analysis
        every sample_every_n candles to prevent look-ahead bias.
        """
        if self.market_data is None:
            self.load_market_data()

        logger.info(f"\n{'#'*60}")
        logger.info("🚀 STARTING HIERARCHICAL MULTI-AGENT BACKTEST")
        logger.info(f"{'#'*60}")
        logger.info(f"Date Range: {self.market_data.index[0]} to {self.market_data.index[-1]}")
        logger.info(f"Total Candles: {len(self.market_data)}")
        logger.info(f"Analysis Sample Rate: Every {sample_every_n} candles\n")

        # Track month for recurring DCA deposits
        last_month = None

        # Run cycle — iterate EVERY candle for stop checks, AI analysis every sample_every_n
        for idx in range(0, len(self.market_data)):
            timestamp = self.market_data.index[idx]
            row = self.market_data.iloc[idx]

            # Monthly DCA Deposit: Inject 10,000 cents ($100) at each new month if USE_DCA is True
            dt = pd.to_datetime(timestamp)
            current_month = dt.month
            if os.getenv("USE_DCA", "true").lower() == "true":
                if last_month is not None and current_month != last_month:
                    self.backtester.deposit(10000.0)
            last_month = current_month

            # 🛡️ ALWAYS check stop levels on EVERY candle (prevents look-ahead bias)
            if hasattr(self, 'backtester') and self.backtester.open_positions:
                try:
                    self.backtester.check_stop_levels(
                        timestamp=str(timestamp),
                        current_price=row['close'],
                        high_price=row.get('high', row['close']),
                        low_price=row.get('low', row['close'])
                    )
                except Exception as e:
                    logger.error(f"Error checking stop levels at {timestamp}: {e}")

            # Only run AI analysis every sample_every_n candles
            if idx % sample_every_n == 0:
                try:
                    self.analyze_at_timestamp(timestamp, row)
                except Exception as e:
                    logger.error(f"Error during analysis at {timestamp}: {e}")
                    continue

        # Close any leftovers
        if self.backtester.open_positions:
            last_price = self.market_data['close'].iloc[-1]
            self.backtester.close_all_positions(
                str(self.market_data.index[-1]),
                last_price
            )

        # Persist trade history log once at the end of backtest
        try:
            import json
            with open("trade_history_log.json", "w", encoding="utf-8") as f:
                json.dump(self.analysis_history, f, indent=2, default=str)
        except Exception as e:
            logger.error(f"Failed to persist trade_history_log.json at end of backtest: {e}")

        report = self.backtester.get_report()
        logger.info(report)
        return report

    def run_live_trading_loop(self, interval_minutes: int = 60):
        """Runs the live automated trading loop using MT5 and the 5-Agent Group"""
        logger.info(f"🚀 STARTING HIERARCHICAL LIVE LOOP (Interval: {interval_minutes} minutes)")
        
        if not self.mt5_connector.connect():
            logger.error("❌ Failed to connect to MetaTrader 5.")
            return

        logger.info("✅ Connection established! Monitoring XAU/USD in real-time...")

        last_analysis_time = None
        
        while True:
            try:
                # 🔍 1. Monitor open positions continuously (every 10 seconds)
                self._monitor_live_positions()

                now = datetime.now()
                
                # 🪙 Token Saver: Skip analysis when position is open — wait for it to close
                if self.open_positions:
                    logger.debug(f"📊 Position open ({len(self.open_positions)}), skipping analysis to save tokens")
                    time.sleep(10)
                    continue
                
                # Check if it is time to run market analysis
                if last_analysis_time is None or (now - last_analysis_time).total_seconds() >= interval_minutes * 60:
                    logger.info(f"⏰ Time to analyze market. Last analysis: {last_analysis_time}")
                    last_analysis_time = now

                    prices = self.mt5_connector.get_price()
                    if not prices:
                        logger.warning("Could not fetch current price. Retrying in 10 seconds...")
                        # Offset next analysis by 10s to try again
                        last_analysis_time = now - timedelta(seconds=(interval_minutes * 60 - 10))
                        time.sleep(10)
                        continue
                    
                    current_price = prices["ask"]
                    logger.info(f"\n[{now}] Current Ask Price: {current_price:.2f}")

                    # Fetch recent historical data from yfinance for technical indicators
                    df = self.data_handler.prepare_for_analysis(
                        symbol=self.config.XAU_USD_SYMBOL, 
                        start=(datetime.now() - timedelta(days=15)).strftime("%Y-%m-%d"),
                        end=(datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
                    )

                    if df.empty or len(df) < 20:
                        logger.error("Not enough market data fetched. Retrying in 60 seconds...")
                        last_analysis_time = now - timedelta(seconds=(interval_minutes * 60 - 60))
                        time.sleep(10)
                        continue

                    # Add EMA 50 & 200
                    df['ema_50'] = df['close'].ewm(span=50, adjust=False).mean()
                    df['ema_200'] = df['close'].ewm(span=200, adjust=False).mean()
                    self.market_data = df  # Sync orchestrator data reference

                    latest_row = df.iloc[-1]
                    timestamp = df.index[-1]
                    
                    # Execute analysis
                    self.analyze_at_timestamp(timestamp, latest_row)

                # Doraemon Scheduled Audit: Every Saturday at 10:00 AM, trigger automated reflection engine
                if now.weekday() == 5 and now.hour == 10 and now.minute == 0 and now.second < 15:
                    try:
                        from agents import TradeReflectionEngine
                        TradeReflectionEngine.run_weekly_reflection("trade_history_log.json")
                    except Exception as ex:
                        logger.error(f"Reflection trigger failed: {ex}")

            except Exception as e:
                logger.error(f"Error in trading loop: {e}")

            time.sleep(10)

    def _generate_reflection_lesson(self, pos: Dict, exit_price: float, pnl_usd: float, close_reason: str) -> str:
        """Generates a dynamic post-mortem lesson using the CEO Agent or intelligent rules"""
        use_mock = os.getenv("USE_MOCK_AI", "false").lower() == "true"
        
        if use_mock:
            if close_reason == "SL":
                return (
                    f"🔴 [Stop Loss]: ออเดอร์ {pos['signal']} ชนตัดขาดทุนที่ ${exit_price:.2f} (ลบ ${abs(pnl_usd):.2f}). "
                    f"สาเหตุ: แรงขายสถาบันหนาแน่นเกินกว่าแนวรับระยะสั้นจะต้านไหว หรืออาจเกิดการกวาดสภาพคล่องของฝั่ง Market Maker (Liquidity Sweep) "
                    f"ก่อนจะดึงราคากลับ ในอนาคตควรเพิ่มความระมัดระวังในการตั้ง SL ให้กว้างขึ้น หรือเลี่ยงการเข้าเทรดในช่วงโมเมนตัมตลาดที่ผันผวนสูงค่ะ"
                )
            elif close_reason == "TP":
                return (
                    f"🟢 [Take Profit]: ออเดอร์ {pos['signal']} ปิดทำกำไรสำเร็จที่ ${exit_price:.2f} (บวก ${pnl_usd:.2f}). "
                    f"สาเหตุ: ตลาดวิ่งเป็นเทรนด์ชัดเจนตามการวิเคราะห์ของทีมวิเคราะห์ Quant และ News โซนวิเคราะห์ Fibo Discount/Premium แข็งแกร่งมาก "
                    f"และราคาขยับตัวอย่างมีระเบียบทำให้ชนเป้าอย่างแม่นยำค่ะ"
                )
            elif close_reason == "BREAKEVEN":
                return (
                    f"🛡️ [Breakeven / หน้าทุน]: ออเดอร์ {pos['signal']} ปิดที่จุดคุ้มทุน/หน้าทุนที่ ${exit_price:.2f}. "
                    f"สาเหตุ: ราคาได้วิ่งบวกไประยะหนึ่งก่อนจะย้อนกลับลงมาชนจุดคุ้มทุน เป็นการบริหารความเสี่ยงที่ดีตามทฤษฎีทุนรักษาความปลอดภัยของระบบค่ะ"
                )
            else:
                return (
                    f"⚪ [Manual Close]: ออเดอร์ {pos['signal']} ถูกปิดด้วยมือที่ ${exit_price:.2f}. "
                    f"สาเหตุ: ปิดออเดอร์ด้วยมือ หรือปิดก่อนหมดชั่วโมงเพื่อหลีกเลี่ยงความเสี่ยงจากข่าวนอกตารางค่ะ"
                )

        # Call OpenRouter API
        prompt = f"""You are the CEO AI Trading Agent. Please write a short, professional, and clear Thai post-mortem reflection on why this trade closed.
Trade Details:
- Symbol: XAU/USD (Gold)
- Direction: {pos['signal']}
- Entry Price: ${pos['entry_price']:.2f}
- Exit Price: ${exit_price:.2f}
- TP Target: ${pos['take_profit']:.2f} | SL Target: ${pos['stop_loss']:.2f}
- Lot Size: {pos.get('lot_size', pos.get('volume', 0.01)):.2f} | Net P&L: ${pnl_usd:.2f}
- Closed Reason: {close_reason} (SL means Hit Stop Loss, TP means Hit Take Profit, BREAKEVEN means Hit Breakeven/Entry price, MANUAL_CLOSE means closed manually by client or expert)
- Original Consensus Reasoning: {pos.get('ceo_reasoning', 'N/A')}

Write a concise reflection in Thai (2-3 sentences) explaining the market dynamics, whether the SL/TP logic was sound, and the lesson we should register in our memory to prevent future losses or repeat wins. Keep it professional, using polite assistant tone (ค่ะ/ครับ)."""
        
        try:
            from agents import call_openrouter_api
            result = call_openrouter_api(prompt, model=self.config.OPENROUTER_MODEL, max_tokens=1000)
            if isinstance(result, dict):
                return result.get("reasoning", str(result))
            return str(result)
        except Exception as e:
            logger.error(f"Failed to generate AI reflection: {e}")
            return f"ระบบขัดข้องในการเรียก AI: {str(e)}"

    def _monitor_live_positions(self):
        """Monitors all open live positions on MT5, checks if they are closed, calculates P&L, generates lessons."""
        if not self.open_positions:
            return

        still_open = []
        _mt5 = self.mt5_connector._get_mt5()  # Use mt5linux client from connector

        for pos in self.open_positions:
            ticket = pos.get("ticket")
            if not ticket:
                continue

            # Check if still open in MT5
            if self.mt5_connector.is_position_open(ticket):
                # --- LIVE TRAILING STOP LOGIC ---
                use_trailing = os.getenv("USE_TRAILING_STOP", "false").lower() == "true"
                if use_trailing:
                    prices = self.mt5_connector.get_price()
                    if prices:
                        entry_price = pos.get("entry_price")
                        sl_price = pos.get("stop_loss")
                        tp_price = pos.get("take_profit")
                        signal = pos.get("signal")
                        
                        # Initialize tracking fields if not present
                        if "trail_phase" not in pos:
                            pos["trail_phase"] = "INITIAL"
                        if "trail_highest" not in pos:
                            pos["trail_highest"] = entry_price
                        if "trail_lowest" not in pos:
                            pos["trail_lowest"] = entry_price
                        if "original_sl_distance" not in pos:
                            pos["original_sl_distance"] = abs(entry_price - sl_price) if sl_price else 10.0

                        sl_dist = pos["original_sl_distance"]
                        if sl_dist <= 0:
                            sl_dist = 10.0 # safety fallback

                        be_trigger_mult = float(os.getenv("TRAIL_BREAKEVEN_TRIGGER", 1.0))
                        lock_trigger_mult = float(os.getenv("TRAIL_LOCK_TRIGGER", 2.0))
                        trail_step = float(os.getenv("TRAIL_STEP", 10.0))

                        be_threshold = sl_dist * be_trigger_mult
                        lock_threshold = sl_dist * lock_trigger_mult

                        new_sl = sl_price
                        modified = False

                        if signal == "BUY":
                            curr_price = prices["bid"]
                            if curr_price > pos["trail_highest"]:
                                pos["trail_highest"] = curr_price
                                modified = True
                            
                            unrealized = pos["trail_highest"] - entry_price

                            # Phase 3: TRAILING (progressive trail)
                            if pos["trail_phase"] in ["LOCKED", "TRAILING"] and unrealized >= lock_threshold:
                                trail_sl = entry_price + (unrealized - trail_step)
                                if trail_sl > new_sl:
                                    new_sl = trail_sl
                                    pos["trail_phase"] = "TRAILING"
                                    modified = True

                            # Phase 2: LOCK 50%
                            elif pos["trail_phase"] in ["BREAKEVEN", "INITIAL"] and unrealized >= lock_threshold:
                                trail_sl = entry_price + (unrealized * 0.5)
                                if trail_sl > new_sl:
                                    new_sl = trail_sl
                                    pos["trail_phase"] = "LOCKED"
                                    modified = True
                                    logger.info(f"🔥 [LIVE Phase 2 Lock] Ticket #{ticket} BUY SL -> {new_sl:.2f} (locked 50% of +{unrealized:.1f})")

                            # Phase 1: BREAKEVEN
                            elif pos["trail_phase"] == "INITIAL" and unrealized >= be_threshold:
                                trail_sl = entry_price + 2.0
                                if trail_sl > new_sl:
                                    new_sl = trail_sl
                                    pos["trail_phase"] = "BREAKEVEN"
                                    modified = True
                                    logger.info(f"🔥 [LIVE Phase 1 BE] Ticket #{ticket} BUY SL -> {new_sl:.2f} (breakeven at +{unrealized:.1f})")

                        elif signal == "SELL":
                            curr_price = prices["ask"]
                            if curr_price < pos["trail_lowest"]:
                                pos["trail_lowest"] = curr_price
                                modified = True
                            
                            unrealized = entry_price - pos["trail_lowest"]

                            # Phase 3: TRAILING (progressive trail)
                            if pos["trail_phase"] in ["LOCKED", "TRAILING"] and unrealized >= lock_threshold:
                                trail_sl = entry_price - (unrealized - trail_step)
                                if trail_sl < new_sl:
                                    new_sl = trail_sl
                                    pos["trail_phase"] = "TRAILING"
                                    modified = True

                            # Phase 2: LOCK 50%
                            elif pos["trail_phase"] in ["BREAKEVEN", "INITIAL"] and unrealized >= lock_threshold:
                                trail_sl = entry_price - (unrealized * 0.5)
                                if trail_sl < new_sl:
                                    new_sl = trail_sl
                                    pos["trail_phase"] = "LOCKED"
                                    modified = True
                                    logger.info(f"🔥 [LIVE Phase 2 Lock] Ticket #{ticket} SELL SL -> {new_sl:.2f} (locked 50% of +{unrealized:.1f})")

                            # Phase 1: BREAKEVEN
                            elif pos["trail_phase"] == "INITIAL" and unrealized >= be_threshold:
                                trail_sl = entry_price - 2.0
                                if trail_sl < new_sl:
                                    new_sl = trail_sl
                                    pos["trail_phase"] = "BREAKEVEN"
                                    modified = True
                                    logger.info(f"🔥 [LIVE Phase 1 BE] Ticket #{ticket} SELL SL -> {new_sl:.2f} (breakeven at +{unrealized:.1f})")

                        # If the target SL has changed, modify the position in MT5
                        if new_sl != sl_price:
                            success = self.mt5_connector.modify_position_sl_tp(ticket, new_sl, tp_price)
                            if success:
                                pos["stop_loss"] = new_sl
                                modified = True
                            else:
                                logger.error(f"Failed to modify SL on MT5 server for ticket #{ticket}")

                still_open.append(pos)
                continue

            # If not open, it has been closed! Let's get the deal details from MT5 history
            logger.info(f"🔔 Live Position #{ticket} has been closed! Querying history from MT5...")
            
            # Fetch history deals for this position
            if True:  # Already connected via mt5_connector
                deals = _mt5.history_deals_get(position=ticket)
            else:
                deals = None
            
            entry_price = pos["entry_price"]
            exit_price = pos["stop_loss"] # Fallback
            pnl_usd = 0.0
            close_comment = ""
            
            if deals:
                # Find the deal representing the exit (DEAL_ENTRY_OUT = 1)
                exit_deal = None
                for deal in deals:
                    if deal.entry == _mt5.DEAL_ENTRY_OUT or deal.entry == 1:
                        exit_deal = deal
                        break
                
                if exit_deal:
                    exit_price = exit_deal.price
                    pnl_usd = exit_deal.profit
                    close_comment = exit_deal.comment
                    logger.info(f"Found exit deal for #{ticket}: Price={exit_price:.2f}, Profit={pnl_usd:.2f}, Comment='{close_comment}'")
            else:
                logger.warning(f"Could not fetch deals for closed position #{ticket} from MT5 history. Using fallback calculations.")
                
            # Determine close reason
            close_reason = "MANUAL_CLOSE"
            
            # Check if comment contains sl/tp
            if close_comment and "[sl" in close_comment.lower():
                close_reason = "SL"
            elif close_comment and "[tp" in close_comment.lower():
                close_reason = "TP"
            # Or check distance to entry price for breakeven (within $1.50)
            elif abs(exit_price - entry_price) <= 1.5:
                close_reason = "BREAKEVEN"
            elif pos["signal"] == "BUY":
                if exit_price <= pos["stop_loss"] + 0.5:
                    close_reason = "SL"
                elif exit_price >= pos["take_profit"] - 0.5:
                    close_reason = "TP"
            elif pos["signal"] == "SELL":
                if exit_price >= pos["stop_loss"] - 0.5:
                    close_reason = "SL"
                elif exit_price <= pos["take_profit"] + 0.5:
                    close_reason = "TP"

            # Calculate pips
            pnl_pips = (exit_price - entry_price) * 10.0 if pos["signal"] == "BUY" else (entry_price - exit_price) * 10.0

            # Generate dynamic lesson learned using AI CEO or fallback
            lesson_learned = self._generate_reflection_lesson(pos, exit_price, pnl_usd, close_reason)

            # Append lesson to memory
            self.learning_memory.append(lesson_learned)
            logger.info(f"🧠 Live Trade Lesson Learned: {lesson_learned}")

        # Update and save
        if len(still_open) < len(self.open_positions):
            if self.mode == "LIVE":
                self.last_trade_timestamp = str(datetime.now())
                self._save_live_state()
        self.open_positions = still_open
        self._save_live_positions()

    def export_results(self, filename: str = "backtest_results.json"):
        """Export analysis results to JSON"""
        import json
        with open(filename, 'w') as f:
            json.dump(self.analysis_history, f, indent=2, default=str)
        logger.info(f"Results exported to {filename}")
