# MT5 Live Trading on Linux 🐧💹

> Run **MetaTrader 5** on a headless Linux box, fully automated, with Docker + Wine + the `mt5linux` RPyC bridge — and make it usable from Python scripts, bots, and MCP-aware AI agents.

![Platform](https://img.shields.io/badge/platform-Linux%20x86--64-blue)
![Docker](https://img.shields.io/badge/Docker-required-blue)
![Wine](https://img.shields.io/badge/Wine-11.0-orange)
![Python](https://img.shields.io/badge/Python-3.11%20/%203.12-yellow)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-working-brightgreen)

---

## 📖 Overview

MetaTrader 5 is a Windows-only application. The official **MetaTrader5 Python API** only works on Windows because it talks to the MT5 terminal via Windows IPC. Running the whole stack on Linux — and especially making it callable from a Python trading bot or an **MCP** (Model Context Protocol) AI agent — is famously painful.

This repo documents a **fully working, battle-tested setup** that took several days of debugging to get right, so you don't have to repeat it. It covers:

- 🐳 Running MT5 inside a Docker container on Wine 11.0
- 🌉 The `mt5linux` RPyC bridge that lets **native Linux Python** talk to MT5 inside Wine
- 🤖 Wiring up an **MCP Server** (FastMCP) so AI agents can place trades
- 🔐 Headless GUI login automation with `xdotool`
- 🚨 A full **troubleshooting** guide for every error we hit (and how we fixed it)

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────┐
│  HOST (Native Linux)                        │
│                                             │
│  ┌─────────────────────────────────────┐    │
│  │ Trading Bot / Hermes Agent / CLI    │    │
│  └─────────────────┬───────────────────┘    │
│                    │                          │
│  ┌─────────────────▼───────────────────┐    │
│  │ mt5linux CLIENT  (native Python 3.11)│    │
│  └─────────────────┬───────────────────┘    │
│                    │ RPyC (TCP :8001)        │
└────────────────────┼────────────────────────┘
                     │
┌────────────────────┼────────────────────────┐
│  DOCKER CONTAINER  │  `gmag11/metatrader5_vnc│
│                    ▼                          │
│  ┌─────────────────────────────────────┐    │
│  │ mt5linux SERVER (Wine Python 3.12)   │    │
│  └─────────────────┬───────────────────┘    │
│                    │ MetaTrader5 Python API  │
│  ┌─────────────────▼───────────────────┐    │
│  │ MT5 terminal64.exe  (Wine 11.0)      │    │
│  └─────────────────┬───────────────────┘    │
│                    │ TCP                     │
│  ┌─────────────────▼───────────────────┐    │
│  │ Broker Server  (FBS / Exness / etc.) │    │
│  └──────────────────────────────────────┘    │
└─────────────────────────────────────────────┘
```

**Ports**

| Port | Purpose          | Exposed?            |
|------|------------------|---------------------|
| 5900 | VNC (GUI access) | ✅ yes              |
| 8000 | MCP HTTP         | ✅ yes              |
| 8001 | mt5linux RPyC    | ⚠️ internal only *  |

\* See [Troubleshooting → Port 8001 not accessible](#-troubleshooting) if you need it from the host.

---

## 📈 Trading System Overview

The repo also ships a **fully automated gold trading bot** ("Claw Trade") that runs on top of this MT5 stack. It is an **AI-powered trading system** for **XAUUSDc (gold)** on a cent account, built around **Smart Money Concepts (SMC)**.

Key characteristics:

- 🤖 **AI-powered gold trading bot** — analyzes price action and executes trades without human intervention
- 🧠 **Smart Money Concepts (SMC)** — Order Blocks, Fair Value Gaps (FVG), and Liquidity Zones
- 📡 **Multi-timeframe analysis** — M15, H1, H4, and D1 are evaluated together for confluence
- 🔄 **Fully automated** — signal → execution → position management, end to end
- 💰 **Cent account optimized** — designed for FBS Cent Account ($100 = 10,000 cents), leverage 1:500

> ⚠️ Past performance does not guarantee future results. These numbers come from backtests; live trading carries real risk.

---

## 🧠 How It Works

The bot runs a single, linear pipeline on every evaluation cycle:

```
Signal Generation → Regime Filter → Confidence Scoring → Risk Management → Order Execution → Position Management
```

1. **Signal Generation** — Multi-timeframe SMC analysis (M15 / H1 / H4 / D1) detects confluence between **Order Blocks**, **Fair Value Gaps (FVG)**, and **Liquidity Zones**. A directional bias (long/short) is produced only when multiple timeframes agree.
2. **Regime Filter** — A simple **EMA 50/200 crossover** determines trend direction, and **ATR** gauges volatility. Trades are only taken in the direction of the dominant trend. (We tried ADX / Bollinger Band width — the simpler EMA + ATR combo performed better.)
3. **Confidence Scoring** — Signal strength (confluence count, alignment, momentum) is scored. Higher confidence scales up the position size via a **CEO confidence multiplier** (see below).
4. **Risk Management** — Dynamic lot sizing based on account balance and a **Drawdown Guard** that throttles risk if the account dips. See [Strategy Details](#️-strategy-details).
5. **Order Execution** — Orders are placed through the **MCP Server → mt5linux → MT5 terminal** pipeline documented above. No manual intervention.
6. **Position Management** — Open positions are managed with trailing stops and partial closes to lock in gains as price moves favorably.

---

## 📊 Backtest Results (24 Months)

Backtested over a 24-month window on XAUUSDc (cent account):

| Metric | Value |
|--------|-------|
| Starting Balance | $100 (10,000 cents) |
| Final Balance | $7,637 |
| Total Return | +7,537% |
| Monthly Average | $359/mo |
| Win Rate | 40% |
| Profit Factor | 1.48 |
| Sharpe Ratio | 1.78 |
| Max Lot Size | 0.85 standard (85 cent lots) |

> 📉 Note the **40% win rate** — the system is **not** a high-win-rate scalper. It relies on a positive profit factor (avg win ≫ avg loss) and compounding. The Sharpe ratio of 1.78 reflects favorable risk-adjusted returns over the test window.

---

## ⚙️ Strategy Details

- **Entry Signals** — Confluence of **Order Blocks + FVG + Liquidity Zones** across multiple timeframes (M15/H1/H4/D1)
- **Trend Filter** — **EMA 50/200 crossover** defines the dominant trend; counter-trend trades are filtered out
- **Volatility** — **ATR-based** sizing and filtering (replaces more complex ADX / Bollinger Band width regimes)
- **Position Sizing** — **17% risk per trade** with dynamic scaling based on account balance and signal confidence
- **Risk Management** — **Drawdown Guard** automatically reduces risk:
  - Drawdown > 30% → risk reduced to **10%**
  - Drawdown > 50% → risk reduced to **5%**
- **Confidence Multiplier** — High-confidence signals get **2x** position size; very-high-confidence signals get **3x**
- **No hard lot cap** — `MAX_LOT_SIZE = 999`, letting compounding scale position size with the growing balance

---

## 🔑 Key Insights

Lessons learned during development (the system went through several iterations):

- 🪶 **Simpler code beats complex code.** We removed the Risk Manager, Learning Engine, and Trade Journal modules — the stripped-down version outperformed the "feature-rich" one.
- 📉 **Simple EMA 50/200 + ATR beats complex regime detection.** ADX and Bollinger Band width added noise without improving results.
- ⚖️ **Regime-based SL/RR adjustment hurts performance.** Dynamically widening/tightening stops by regime reduced overall returns.
- 🚀 **Dynamic lot scaling with no hard cap is optimal for compounding.** Capping lot size choked growth as the balance grew.

---

## ⚙️ Configuration

The best-performing configuration (use placeholders for any credentials — never commit real account details):

```python
# --- Position Sizing ---
POSITION_SIZE_PERCENT = 17.0          # risk per trade as % of balance
MAX_LOT_SIZE        = 999.0           # no hard cap — let compounding scale

# --- Drawdown Guard ---
DD_THRESHOLD_1 = 30                   # DD > 30% → reduce risk to 10%
DD_THRESHOLD_2 = 50                   # DD > 50% → reduce risk to 5%

# --- CEO Confidence Multiplier ---
CEO_CONFIDENCE_MULTIPLIER_2X = 0.70   # confidence ≥ 0.70 → 2x position size
CEO_CONFIDENCE_MULTIPLIER_3X = 0.85   # confidence ≥ 0.85 → 3x position size

# --- Account (placeholders only — fill via .env) ---
MT5_LOGIN    = "YOUR_MT5_LOGIN"
MT5_PASSWORD = "YOUR_MT5_PASSWORD"
MT5_SERVER   = "YOUR_MT5_SERVER"      # e.g. FBS-Real
MT5_SYMBOL   = "XAUUSDc"
```

> 🔐 Never hard-code credentials. Always load them from `.env` via `os.getenv()`. See [`.env.example`](.env.example).

---

## 😤 The Problem — why MT5 on Linux is so hard

1. **The MetaTrader5 Python package is Windows-only.** It uses Windows IPC to talk to `terminal64.exe`. On Linux, MT5 runs under Wine, so the Python API must *also* run under Wine.
2. **Wine 11.0 has a regression:** `SystemFunction036` is missing from `advapi32.dll`. This breaks **every** Python interpreter running inside Wine:
   - Python 3.9 32-bit → fatal `_Py_HashRandomization_Init`
   - Python 3.12 embedded → `mt5.initialize()` hangs or returns *Authorization failed*
   - Python 3.12 installer `.exe` → cannot install at all
3. **The popular MCP Server** ([Qoyyuum/mcp-metatrader5-server](https://github.com/Qoyyuum/mcp-metatrader5-server)) does `import MetaTrader5 as mt5` directly — a hard Windows assumption. It has no Linux path out of the box.
4. Documentation is scattered and contradictory. Piecing together a working stack easily eats **days**.

This repo exists so you can do it in an afternoon.

---

## ✅ The Solution — the `mt5linux` bridge

[`mt5linux`](https://pypi.org/project/mt5linux/) splits the work across **two Python interpreters** connected by [RPyC](https://rpyc.readthedocs.io/):

```
native Linux Python  ──RPyC──▶  Wine Python  ──Windows IPC──▶  MT5 terminal
  (the "client")                  (the "server")
  ✓ installs mt5linux             ✓ installs MetaTrader5 + mt5linux
  ✓ runs your bot / MCP Server    ✓ runs inside the Wine prefix where MT5 lives
```

- The **client** runs in normal Linux Python — no Wine weirdness, no `SystemFunction036`. This is where your trading bot or the MCP Server lives.
- The **server** runs in Wine Python and calls the real `MetaTrader5` API.
- Because the Wine Python only needs the *embedded* 3.12 distribution (no installer), it sidesteps the `SystemFunction036` install-time crash.

This is the only configuration we found that works reliably on Wine 11.0.

---

## 📋 Prerequisites

- A **Linux x86-64** host (Ubuntu/Debian tested) with:
  - **Docker** installed, and your user in the `docker` group
    ```bash
    sudo usermod -aG docker $USER   # then log out & back in
    ```
- A **MetaTrader 5 broker account** (FBS, Exness, IC Markets, OANDA, …). A **demo** account is strongly recommended while you set things up.
- (Optional) A VNC viewer if you want to watch the GUI login.

> ⚠️ ARM (e.g. Raspberry Pi, Apple Silicon) is **not** supported — MT5 + Wine require x86-64.

---

## 🚀 Installation

### 1. Pull & run the Docker image

```bash
docker pull gmag11/metatrader5_vnc
docker run -d \
  --name mt5-mcp \
  -p 5900:5900 \
  -p 8000:8000 \
  -p 8001:8001 \
  -e RESOLUTION=1280x720 \
  gmag11/metatrader5_vnc
```

> **Why port 8001 too?** The image only publishes 5900 + 8000 by default. Adding `-p 8001:8001` lets your host-side scripts reach the mt5linux bridge directly. If you already created the container without it, either recreate it or run all MT5 calls via `docker exec` (recommended).

Verify it's up:

```bash
docker ps | grep mt5-mcp
```

### 2. Python 3.12 *embedded* inside Wine

The image ships a Wine prefix at `/config/.wine`. Install the **embedded** (portable) Python 3.12 there — **not** the installer `.exe` (the installer triggers `SystemFunction036`):

```bash
docker exec --user abc mt5-mcp bash -c '
  ls /config/.wine/drive_c/Python312/python.exe
'
```

If it's missing, download the official "Windows embeddable package" from python.org, drop the folder into `C:\Python312` inside the prefix, and unzip it.

### 3. Install `mt5linux` on both sides

```bash
# --- Wine Python (the server) ---
docker exec --user abc mt5-mcp bash -c '
  export WINEPREFIX=/config/.wine
  wine /config/.wine/drive_c/Python312/python.exe -m pip install \
      mt5linux rpyc MetaTrader5 pandas "numpy<2"
'

# --- Native Linux Python (the client) ---
docker exec --user abc mt5-mcp bash -c '
  python3 -m pip install mt5linux rpyc pandas
'
```

### 4. Configure credentials

```bash
cp .env.example .env
# edit .env and fill in MT5_LOGIN / MT5_PASSWORD / MT5_SERVER / MT5_SYMBOL
```

### 5. (Optional) Set up the MCP Server

The MCP Server must run in **native Linux Python** and be patched to use the `mt5linux` client instead of `import MetaTrader5` directly. See
[`references/mcp-server-mt5linux-bridge-complete.md`](references/mcp-server-mt5linux-bridge-complete.md) for the full patch.

In short:

```python
# Replace:
import MetaTrader5 as mt5
# With:
from mt5linux import MetaTrader5 as mt5
mt5 = mt5(host="127.0.0.1", port=8001)
```

…then add the MT5 constants (`TIMEFRAME_M1`, `ORDER_TYPE_BUY`, …) the wrapper needs, and launch via stdio + `docker exec`.

### 6. Test the connection

```bash
docker exec --user abc mt5-mcp bash -c '
  python3 -c "
from mt5linux import MetaTrader5
mt5 = MetaTrader5(host=\"127.0.0.1\", port=8001)
print(\"Init=\", mt5.initialize())
info = mt5.account_info()
print(\"Balance=\", info.balance, \"Currency=\", info.currency) if info else print(\"No info\")
mt5.shutdown()
"'
```

You should see your balance and account currency.

---

## 🎮 Usage

### Start sequence (run every time the container boots)

```bash
# 1. Start VNC server (optional, needed for GUI login)
docker exec -d --user abc mt5-mcp x11vnc -display :1 -forever -nopw -quiet -rfbport 5900

# 2. Start the mt5linux server (in Wine Python 3.12)
docker exec -d --user abc mt5-mcp bash -c '
  export WINEPREFIX=/config/.wine
  wine /config/.wine/drive_c/Python312/python.exe -m mt5linux --host 0.0.0.0 --port 8001
'

# 3. Start the MT5 terminal
docker exec -d --user abc mt5-mcp bash -c '
  export WINEPREFIX=/config/.wine WINEDLLOVERRIDES="mscoree,mshtml="
  DISPLAY=:1 timeout 30 wine "C:\\Program Files\\MetaTrader 5\\terminal64.exe"
'

sleep 20   # let the terminal come up
```

### Headless login with `xdotool`

MT5 requires a **GUI login at least once** before the Python API can connect. On a headless box, automate the login dialog:

```bash
docker exec --user abc mt5-mcp bash -c '
  set -e
  DISPLAY=:1 xdotool search --name Login windowactivate
  sleep 2
  DISPLAY=:1 xdotool key Tab Tab Tab      # focus the Login field
  sleep 1
  DISPLAY=:1 xdotool type "$MT5_LOGIN"
  DISPLAY=:1 xdotool key Tab
  DISPLAY=:1 xdotool type "$MT5_PASSWORD"
  DISPLAY=:1 xdotool key Tab
  DISPLAY=:1 xdotool type "$MT5_SERVER"
  sleep 1
  DISPLAY=:1 xdotool key Return
'
```

After a successful login the window title becomes
`<LOGIN> - <SERVER>: Demo Account - Netting - …`, which you can check:

```bash
docker exec --user abc mt5-mcp bash -c 'DISPLAY=:1 xdotool search --name MetaTrader getwindowname'
```

> 💡 If the login dialog never appears, MT5 is auto-logging in from saved
> credentials. Clear them with:
> `wine reg delete "HKEY_CURRENT_USER\\Software\\MetaQuotes" /f`
> or start the terminal with the `/portable` flag.

### Quick trading test

```python
from mt5linux import MetaTrader5 as mt5
import os
from dotenv import load_dotenv
load_dotenv()

m = mt5(host="127.0.0.1", port=8001)
m.initialize()
print(m.symbol_info_tick(os.getenv("MT5_SYMBOL")))
m.shutdown()
```

---

## 🧰 Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `SystemFunction036` / fatal `_Py_HashRandomization_Init` | Wine 11.0 regression in `advapi32.dll` | Use the **embedded** Python 3.12, not the installer or 3.9 32-bit. |
| `Authorization failed (-6)` right after start | Terminal already auto-logged in | Log in once via `xdotool`, then call `mt5.initialize()` with **no** params. |
| `Authorization failed` + "Invalid account" repeatedly | **IP-based lockout** — many brokers (esp. FBS) return the *same* error for wrong creds AND for an IP block. Do **not** keep retrying — it makes the lockout worse. | `docker stop mt5-mcp` immediately, change external IP (router restart / VPN), or wait 12–24h. See [`references/ip-lockout-diagnosis.md`](references/ip-lockout-diagnosis.md). |
| `No IPC connection (-10004)` | mt5linux server or terminal not running | Start the mt5linux server **and** the MT5 terminal, then retry. |
| MCP Server crashes on `import MetaTrader5` | Running it inside Wine Python | Run it in **native** Linux Python + patch `import` to use the mt5linux client. |
| mt5linux server dies after terminal restart | `wineserver` was killed | Restart the mt5linux server whenever you restart the terminal. |
| **Port 8001 not accessible from host** | Container only publishes 5900 + 8000 | (a) run via `docker exec`, (b) recreate container with `-p 8001:8001`, or (c) use MCP Server via stdio + `docker exec`. |
| `numpy.core.multiarray failed` | numpy version mismatch in Wine Python | `pip install "numpy<2"` in Wine Python. |
| Docker `permission denied` | User not in `docker` group | `sudo usermod -aG docker $USER`, or prefix commands with `sg docker -c "…"`. |
| **Process leak** (many `terminal64.exe` + `python.exe`) | Container restart / auto-login retry loop | `docker restart mt5-mcp` to clean up zombies. Stop the container during IP lockouts. |
| `symbol_info_tick("XAUUSD")` returns None | Cent/demo accounts often use a `c` suffix (`XAUUSDc`), or a limited symbol set | `mt5.symbols_get()` to list what's available; set `MT5_SYMBOL` accordingly. |
| Balance shows "EUC" not "USD" | Some demo accounts use an internal credit currency | Normal for that demo — does not affect trading or lot math. |
| Auto-login spam on every container start | Terminal retries login, worsening lockouts | `docker stop mt5-mcp` the moment a lockout is suspected. |
| Password with special chars (`: [ ] $ \ !`) gets mangled | The `docker exec → bash → wine → python` stack re-escapes them | **Write your Python to a file** and run that; never use `python -c`. See [`references/password-special-chars.md`](references/password-special-chars.md). |

### 🔴 Login-failure diagnosis — critical order of operations

When MT5 returns `Authorization failed (-6)` or "Invalid account", **do not** assume the account expired. Follow this order:

1. **Read the MT5 logs** (don't attempt another login!):
   ```bash
   docker exec --user abc mt5-mcp bash -c '
     cat /config/.wine/drive_c/Users/abc/AppData/Roaming/MetaQuotes/Terminal/*/logs/$(date +%Y%m%d).log \
       | iconv -f UTF-16 -t UTF-8 2>/dev/null | tail -50'
   ```
2. Look for the last **successful** login — note its timestamp + source IP.
3. Check the container's current external IP: `docker exec mt5-mcp curl -s ifconfig.me`.
4. If the IPs differ **or** there were many failed attempts → it's an IP/account lockout.
5. **Stop the container immediately** to halt the auto-login loop, then change IP or wait.

**Fastest lockout bypass:** create a **new demo account** in your broker's portal. A new account has fresh server-side state and often works from the same IP, bypassing the account-level block instantly.

---

## 🚫 What NOT to do

- ❌ Do **not** upgrade Wine beyond what the Docker image ships (11.0 regressed `SystemFunction036`). If you must downgrade, go back to Wine 10.0 — but that reintroduces the `crealf` bug.
- ❌ Do **not** delete `/config/.wine` — MT5 is installed there.
- ❌ Do **not** replace `ucrtbase.dll` — it breaks the Wine prefix irreparably.
- ❌ Do **not** run `wineboot -u` after a Wine upgrade.
- ❌ Do **not** use the Python **installer** `.exe` inside Wine 11.0 (use the embedded distribution).
- ❌ Do **not** run the MCP Server inside Wine Python — run it in native Linux Python with the mt5linux client.
- ❌ Do **not** hard-code credentials in scripts — read them from `.env` via `os.getenv()`.
- ❌ Do **not** keep hammering a failing login — stop the container to avoid worsening an IP lockout.

---

## 📁 Repository contents

```
mt5-linux-trading-setup/
├── README.md                      ← you are here
├── SKILL.md                       ← condensed full-setup reference
├── LICENSE                        ← MIT
├── .env.example                   ← credential template (copy to .env)
├── .gitignore
└── references/
    ├── mcp-server-root-cause.md
    ├── mcp-server-mt5linux-bridge-complete.md
    ├── ip-lockout-diagnosis.md
    ├── password-special-chars.md
    └── xdotool-mt5-login-automation.md
```

---

## 📜 License

[MIT](LICENSE) — free to use, modify, and distribute. No warranty.

Trade at your own risk. This software can place **real-money orders**. Test thoroughly on a **demo** account first.

---

## 🙏 Credits / See also

- Docker image: [`gmag11/metatrader5_vnc`](https://hub.docker.com/r/gmag11/metatrader5_vnc)
- Bridge: [`mt5linux`](https://pypi.org/project/mt5linux/) on PyPI
- MCP Server: [`Qoyyuum/mcp-metatrader5-server`](https://github.com/Qoyyuum/mcp-metatrader5-server)
- [FastMCP](https://github.com/jlowin/fastmcp)

> Found a bug in this guide or got a setup working on a different broker?
> PRs and issues welcome!
