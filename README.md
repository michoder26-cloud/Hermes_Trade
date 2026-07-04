# 🤖 Claw Trade — XAU/USD Multi-Agent Trading System

> **Automated gold trading with AI-powered multi-agent analysis, dynamic position sizing, and MCP-based live execution.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://python.org)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Status](https://img.shields.io/badge/Status-Active-success)]()

---

## 📊 Performance (24-Month Backtest)

| Metric | Conservative (1.5%) | Aggressive (17% Dynamic) |
|--------|-------------------|-------------------------|
| **Starting Balance** | $10,000 | $100 (Cent) |
| **Final Balance** | $20,838 | $7,637 |
| **Total Return** | +108.38% | **+7,537%** |
| **Avg Monthly** | ~$21 | **~$359** |
| **Win Rate** | 40.2% | 40.2% |
| **Profit Factor** | 1.48 | 1.48 |
| **Max Drawdown** | -24% | -24% |

> 📌 **Cent Account:** $100 → $7,637 in 21 months with 17% dynamic lot scaling.

---

## 🧠 Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Hermes Agent                       │
│  ┌──────────────────────────────────────────────┐   │
│  │           Head Trader (คุณบอส)                │   │
│  │    ┌────────┐ ┌────────┐ ┌──────┐ ┌──────┐   │   │
│  │    │ Quant  │ │ News  │ │ Bull │ │ Bear │   │   │
│  │    │Analyst│ │Analyst│ │Agent │ │Agent │   │   │
│  │    └────────┘ └────────┘ └──────┘ └──────┘   │   │
│  │         └──────────┬──────────┘               │   │
│  │               ┌────┴────┐                     │   │
│  │               │  CEO    │                     │   │
│  │               │  Agent  │                     │   │
│  │               └─────────┘                     │   │
│  └──────────────────────────────────────────────┘   │
│                        │                              │
│              Signal via JSON file                     │
│                        │                              │
│  ┌──────────────────────────────────────────────┐   │
│  │           MCP Server (stdio)                  │   │
│  │         /opt/mcp-mt5/src/mcp_mt5/             │   │
│  └──────────────────┬───────────────────────────┘   │
│                     │                                 │
└─────────────────────┼─────────────────────────────────┘
                      │
         ┌────────────┴────────────┐
         │  Docker: mt5-mcp        │
         │  ┌──────────────────┐   │
         │  │  Wine 11.0      │   │
         │  │  Python 3.12    │   │
         │  │  MetaTrader5    │   │
         │  │  FBS-Real       │   │
         │  └──────────────────┘   │
         └─────────────────────────┘
                      │
               ┌──────┴──────┐
               │   FBS Broker │
               │  (Cent Acct) │
               └─────────────┘
```

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- Docker (for MT5 container)
- FBS MT5 Account (Real or Demo)

### 1. Clone & Install
```bash
git clone https://github.com/michoder26-cloud/Hermes_Trade.git
cd Hermes_Trade
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment
```bash
cp .env.example .env
# Edit .env with your credentials:
#   MT5_LOGIN=5050452
#   MT5_PASSWORD=your_password
#   MT5_SERVER=FBS-Real
#   POSITION_SIZE_PERCENT=17.0
#   MAX_LOT_SIZE=999.0  # Dynamic — no hard cap
```

### 3. Start MT5 Container
```bash
docker compose up -d
```

### 4. First-Time MT5 Login (VNC)
1. Open VNC client → `192.168.0.234:5900` (no password)
2. Open MT5 → File → Login to Trade Account
3. Enter: Login=5050452, Server=FBS-Real, Password=your_password
4. Tools → Options → Expert Advisors → ✅ Allow Automated Trading

### 5. Start mt5linux Server
```bash
docker exec --user abc mt5-mcp bash -c 'export WINEPREFIX=/config/.wine && wine /config/.wine/drive_c/Python312/python.exe -m mt5linux --host 0.0.0.0 --port 8001'
```

### 6. Run Backtest
```bash
python scratch/run_2year_backtest.py
```

---

## ⚙️ Configuration

### Position Sizing

| Parameter | Default | Description |
|-----------|---------|-------------|
| `POSITION_SIZE_PERCENT` | 17.0 | % of balance risked per trade |
| `MAX_LOT_SIZE` | 999.0 | Dynamic — no hard cap (drawdown guard protects) |
| `FIXED_LOT_SIZE` | 0.0 | Set >0 to use fixed lot instead of % risk |

### Drawdown Guard (Automatic Risk Reduction)

| Drawdown | Risk Reduced To |
|----------|----------------|
| > 30% | 10% |
| > 50% | 5% |

### CEO Confidence Multiplier

| Confidence | Lot Multiplier |
|------------|---------------|
| ≥ 95% | 3x |
| ≥ 90% | 2x |

### Cent Account Conversion
- 1 cent lot = 0.01 standard lot
- 85 cent lots = 0.85 standard lots
- Broker limit 5 lots → 500 cent lots

---

## 🧪 Multi-Agent Pipeline

### 1. Quant Analyst
- Technical analysis: RSI, MACD, EMA 50/200, Bollinger Bands, ATR
- Fibonacci levels & circles
- Market regime detection (Trending/Ranging/High Volatility)

### 2. News Analyst
- Fundamental bias detection
- Breaking news impact assessment

### 3. Bull Agent
- Constructs bullish case based on technical + fundamental data

### 4. Bear Agent
- Constructs bearish case based on technical + fundamental data

### 5. CEO Agent
- Final decision maker: BUY, SELL, or HOLD
- Confidence score (0-100%)
- Considers all agent arguments + learning memory

---

## 📈 Trading Rules

### Timeframes
- **Primary:** H1 (1-hour)
- **Secondary:** M15 (15-minute, fallback when H1 has no signal)

### Entry Conditions
- CEO confidence ≥ 85% (H1) or ≥ 75% (M15)
- Multi-agent consensus
- Fibonacci zone alignment
- Regime-appropriate strategy

### Risk Management
- Dynamic position sizing (% of balance)
- Drawdown guard (auto-reduces risk)
- Trailing stop (adaptive by regime)
- Max 2 trades/day
- Learning memory (1,655+ lessons)

---

## 🐳 Docker Setup (MT5 on Linux)

### Container: `mt5-mcp`
- **Image:** `gmag11/metatrader5_vnc`
- **Wine:** 11.0 (upgraded from 10.0 — fixes `crealf` bug)
- **Python:** 3.12 embedded (not installer — avoids GUI dependency)
- **MetaTrader5:** 5.0.5735
- **Ports:** 5900 (VNC), 8000 (MCP HTTP), 8001 (mt5linux RPyC)

### VNC Access
- Address: `192.168.0.234:5900`
- No password required
- Display: `:1` (Xvnc)

### Known Issues
| Issue | Fix |
|-------|-----|
| `crealf` unimplemented | Upgrade Wine 10.0 → 11.0 |
| `SystemFunction036` | Use embedded Python (not installer) |
| `No IPC connection` | Login via VNC first |
| `Authorization failed` | Wrong server/password — check FBS credentials |

---

## 🔄 Live Trading Workflow

```
1. Orchestrator analyzes market (every 24 H1 candles)
2. If signal found → writes pending_trade_signal.json
3. Head Trader reads signal
4. Head Trader calls MCP tool: order_send()
5. MCP Server → MT5 (Wine) → FBS Broker
6. Trade executed!
```

### MCP Server
- **Location:** `/opt/mcp-mt5/src/mcp_mt5/`
- **Transport:** stdio (via Hermes config)
- **Tools:** initialize, login, get_account_info, order_send, etc.

---

## 📁 Project Structure

```
Claw_Trade/
├── src/
│   ├── orchestrator.py      # Main trading engine
│   ├── agents.py             # AI agents (Quant, News, Bull, Bear, CEO)
│   ├── backtester.py         # Backtesting framework
│   ├── config.py             # Configuration
│   ├── data_handler.py       # Data fetching & preprocessing
│   ├── ai_provider.py        # AI provider (OpenRouter, Ollama, Mock)
│   └── mt5_connector.py      # MT5 connector (mt5linux)
├── scratch/
│   ├── run_2year_backtest.py # 24-month backtest script
│   └── *.json                # Backtest results
├── docker-compose.yml        # MT5 Docker setup
├── .env                      # Environment variables
└── README.md
```

---

## 🏆 Backtest History

| Version | Risk | Max Lot | Return | Note |
|---------|------|---------|--------|------|
| v1 (no cap) | 1.5% | Unlimited | +514,292% | Unrealistic — no broker support |
| v2 (fixed cap) | 1.5% | 2.0 | +108% | Too conservative |
| v3 (cent acct) | 7.5% | 0.3 | +159% | Better for cent |
| **v4 (dynamic)** | **17.0%** | **999.0** | **+7,537%** | **Best — dynamic + guard** |

---

## 🛠️ Tech Stack

- **Language:** Python 3.11+
- **AI:** OpenRouter (DeepSeek V4 Flash) / Mock AI
- **Broker:** FBS (MT5)
- **Container:** Docker (gmag11/metatrader5_vnc)
- **Wine:** 11.0 (Linux compatibility layer)
- **MCP:** FastMCP 3.4.2
- **Data:** Yahoo Finance (yfinance) / MT5 historical

---

## ⚠️ Disclaimer

**Trading involves substantial risk.** This system is for educational/research purposes. Past backtest performance does not guarantee future results. Always test with a demo account first.

---

## 📝 License

MIT License — see [LICENSE](LICENSE) for details.
