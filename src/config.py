"""Configuration for XAU/USD Trading System"""
import os
from typing import Optional
from datetime import datetime
from dotenv import load_dotenv

load_dotenv(override=True)

class Config:
    """Base configuration"""

    # ────────────────────────────────────────────────
    # AI Provider Configuration (Multi-Provider Support)
    # ────────────────────────────────────────────────
    # Available providers: openrouter, ollama, ollama-cloud, mock
    AI_PROVIDER = os.getenv("AI_PROVIDER", "openrouter").lower()

    # OpenRouter (z.ai / openrouter.ai)
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
    OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3-70b-instruct")

    # Ollama (Local/Cloud)
    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3")

    # Ollama Cloud (ollama.com — OpenAI-compatible, hosted models)
    OLLAMA_CLOUD_API_KEY = os.getenv("OLLAMA_CLOUD_API_KEY")
    OLLAMA_CLOUD_MODEL = os.getenv("OLLAMA_CLOUD_MODEL", "glm-5.2")

    # Zhipu AI (GLM-5.2, chat.z.ai)
    ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY")
    ZHIPU_MODEL = os.getenv("ZHIPU_MODEL", "glm-5.2")

    # Trading Settings
    XAU_USD_SYMBOL = os.getenv("XAU_USD_SYMBOL", "GC=F")
    MT5_SYMBOL = os.getenv("MT5_SYMBOL", "XAUUSD")
    BACKTESTING_START_DATE = os.getenv("BACKTESTING_START_DATE", "2023-01-01")
    BACKTESTING_END_DATE = os.getenv("BACKTESTING_END_DATE", "2024-12-31")
    INITIAL_BALANCE = float(os.getenv("INITIAL_BALANCE", 10000))
    POSITION_SIZE_PERCENT = float(os.getenv("POSITION_SIZE_PERCENT", 7.5))
    FIXED_LOT_SIZE = float(os.getenv("FIXED_LOT_SIZE", 0.0)) # Use 0 to enable dynamic scaling
    MAX_LOT_SIZE = float(os.getenv("MAX_LOT_SIZE", 999.0))  # Dynamic — no hard cap, drawdown guard protects
    MAX_DAILY_TRADES = int(os.getenv("MAX_DAILY_TRADES", 10))

    # Risk Management
    MAX_DRAWDOWN_PERCENT = float(os.getenv("MAX_DRAWDOWN_PERCENT", 10.0))
    RISK_REWARD_RATIO = float(os.getenv("RISK_REWARD_RATIO", 1.5))
    MAX_OPEN_POSITIONS = int(os.getenv("MAX_OPEN_POSITIONS", 2))
    BASE_LOT_SIZE = float(os.getenv("BASE_LOT_SIZE", 0.1))
    USE_FIXED_SL_TP = os.getenv("USE_FIXED_SL_TP", "false").lower() == "true"
    FIXED_SL_USD = float(os.getenv("FIXED_SL_USD", 10.0))
    FIXED_TP_USD = float(os.getenv("FIXED_TP_USD", 20.0))

    # ATR-Based Dynamic SL (Anti-SL Hunt Upgrade)
    ATR_PERIOD = int(os.getenv("ATR_PERIOD", 5))
    ATR_SL_MULTIPLIER = float(os.getenv("ATR_SL_MULTIPLIER", 1.0))
    MIN_SL_USD = float(os.getenv("MIN_SL_USD", 5.0))

    # Multi-Phase Trailing Stop
    TRAIL_BREAKEVEN_TRIGGER = float(os.getenv("TRAIL_BREAKEVEN_TRIGGER", 1.0))  # Move SL to breakeven when profit >= 1.0x SL distance
    TRAIL_LOCK_TRIGGER = float(os.getenv("TRAIL_LOCK_TRIGGER", 2.0))  # Lock 50% profit when profit >= 2.0x SL distance
    TRAIL_STEP = float(os.getenv("TRAIL_STEP", 10.0))  # Progressive trail step size in USD

    # Data
    DATA_SOURCE = os.getenv("DATA_SOURCE", "yfinance")
    YFINANCE_INTERVAL = os.getenv("YFINANCE_INTERVAL", "1h")

    # Notifications
    SLACK_WEBHOOK_URL: Optional[str] = os.getenv("SLACK_WEBHOOK_URL")
    EMAIL_RECIPIENT: Optional[str] = os.getenv("EMAIL_RECIPIENT")

    @classmethod
    def validate(cls) -> bool:
        """Validate required configurations"""
        provider = cls.AI_PROVIDER.lower()

        if provider == "openrouter" and not cls.OPENROUTER_API_KEY:
            raise ValueError("OPENROUTER_API_KEY is required when using OpenRouter")

        if provider == "zhipu" and not cls.ZHIPU_API_KEY:
            raise ValueError("ZHIPU_API_KEY is required when using Zhipu AI")

        if provider == "ollama":
            # Ollama can be local or remote, validate later at runtime
            pass

        if provider == "ollama-cloud" and not cls.OLLAMA_CLOUD_API_KEY:
            raise ValueError("OLLAMA_CLOUD_API_KEY is required when using Ollama Cloud")

        return True

class BacktestConfig(Config):
    """Backtesting specific configuration"""
    MODE = "BACKTEST"
    PAPER_TRADING = False
    REAL_TRADING = False

class PaperTradingConfig(Config):
    """Paper trading configuration (simulated)"""
    MODE = "PAPER"
    PAPER_TRADING = True
    REAL_TRADING = False

class LiveTradingConfig(Config):
    """Live trading configuration"""
    MODE = "LIVE"
    PAPER_TRADING = False
    REAL_TRADING = True
    BROKER_API_KEY = os.getenv("BROKER_API_KEY")
    BROKER_ACCOUNT_ID = os.getenv("BROKER_ACCOUNT_ID")
