---
name: mt5-live-trading-setup
description: Complete MT5 live trading setup on Linux via Docker + Wine + mt5linux. Works with FBS or any MT5 broker. MCP Server requires the mt5linux bridge on Linux.
tags: [mt5, live-trading, docker, wine, mt5linux, fbs, xau-usd, cent-account, mcp-server]
---

# MT5 Live Trading Setup — Complete Guide

## Architecture (WORKING)
```
Hermes Agent (Head Trader)
    ↓ reads pending_trade_signal.json
    ↓ runs Python script via terminal
mt5linux client (host/native Python 3.11)
    ↓ RPyC :8001
mt5linux server (Wine Python 3.12 in Docker)
    ↓
MT5 terminal64.exe (Wine 11.0)
    ↓
FBS Broker (Demo: YOUR_MT5_SERVER)
```

## Root Cause: Why MCP Server Fails on Linux

**MCP Server (Qoyyuum/mcp-metatrader5-server) is designed for Windows.**
- It does `import MetaTrader5 as mt5` directly
- MetaTrader5 Python API only works on Windows (uses Windows IPC to talk to terminal64.exe)
- On Linux, MT5 runs in Wine — Python API must also run in Wine
- **Wine 11.0 has a bug (`SystemFunction036` missing in advapi32.dll)** that breaks ALL Python versions inside Wine:
  - Python 3.9 32-bit: `SystemFunction036` error → Fatal Python error
  - Python 3.12 embedded: `mt5.initialize()` hangs or returns Authorization failed
  - Python 3.11 embedded: same hang/fail
  - Python 3.12 installer (.exe): `SystemFunction036` prevents installation

**How other Linux users solve this:** They use **mt5linux** (PyPI package) which bridges native Linux Python → RPyC → Wine Python → MT5 API. The MCP Server must be patched to use mt5linux client instead of direct `import MetaTrader5`.

**Why it only affects our machine:** We upgraded Wine 10.0 → 11.0 to fix a different bug (`crealf`), but Wine 11.0 introduced the `SystemFunction036` regression. Wine 10.0 + Python 3.9 32-bit worked fine previously.

## Solution: MCP Server + mt5linux Bridge

The MCP Server needs to run in **native Linux Python** (not Wine) and use **mt5linux client** to connect to MT5 via RPyC.

### Patching MCP Server (done, needs completion)
1. Replace `import MetaTrader5 as mt5` with mt5linux wrapper
2. Add ALL MT5 constants (TIMEFRAME_M1, ORDER_TYPE_BUY, etc.) to wrapper module
3. Run MCP Server with container's venv Python: `/opt/mcp-mt5/venv/bin/python`
4. Install mt5linux + rpyc + pandas in venv

See `references/mcp-server-mt5linux-patch-session.md` for full patch details.

## Container: mt5-mcp
- **Image:** `gmag11/metatrader5_vnc`
- **Ports:** 5900 (VNC), 8000 (MCP HTTP), 8001 (mt5linux RPyC)
- **User:** `abc` (uid 911) — use `sg docker -c "..."` for access
- **Wine prefix:** `/config/.wine`
- **Display:** `:1` (Xvfb or Xvnc)
- **Wine:** 11.0 (buggy — `SystemFunction036` breaks Python API)
- **Python in Wine:** 3.12 embedded at `/config/.wine/drive_c/Python312/python.exe`
- **Python native:** 3.11 at `/usr/bin/python3`
- **MCP Server:** `/opt/mcp-mt5/src/mcp_mt5/` (venv at `/opt/mcp-mt5/venv/`)
- **mt5linux:** installed in Wine Python 3.12 AND native Python 3.11

## Account Info (template — replace with your own)
- **Demo account (recommended for setup):** Login=YOUR_MT5_LOGIN, Server=YOUR_MT5_SERVER, Password=YOUR_MT5_PASSWORD
  - Keep a **spare** demo account on hand — if one gets IP-locked out, a fresh account bypasses the account-level block instantly (see `references/ip-lockout-diagnosis.md`).
- **Real account:** Login=YOUR_MT5_LOGIN, Server=YOUR_MT5_SERVER, Password=YOUR_MT5_PASSWORD
- **Demo balance/currency:** many FBS demos use EUC (internal credit currency), not USD — does not affect trading.
- **Leverage:** typically 1:500 on demo.
- **Symbol:** demo accounts often expose the **cent** variant, e.g. `XAUUSDc` (not `XAUUSD`). Run `mt5.symbols_get()` to see what YOUR account offers.

## Full Startup Sequence (EVERY TIME)

```bash
# 1. Start VNC
sg docker -c "docker exec --user abc mt5-mcp bash -c 'x11vnc -display :1 -forever -nopw -quiet -rfbport 5900 &'"

# 2. Start mt5linux server (in Wine Python 3.12)
sg docker -c "docker exec --user abc mt5-mcp bash -c 'export WINEPREFIX=/config/.wine && wine /config/.wine/drive_c/Python312/python.exe -m mt5linux --host 0.0.0.0 --port 8001 &'"

# 3. Start MT5 terminal
sg docker -c "docker exec --user abc mt5-mcp bash -c 'export WINEPREFIX=/config/.wine WINEDLLOVERRIDES=\"mscoree,mshtml=\" && DISPLAY=:1 timeout 30 wine \"C:\\\\Program Files\\\\MetaTrader 5\\\\terminal64.exe\" &'"

# 4. Wait for terminal to start (20s)
sleep 20

# 5. Login via xdotool (automates VNC login)
sg docker -c "docker exec --user abc mt5-mcp bash -c 'DISPLAY=:1 xdotool search --name Login windowactivate && sleep 2 && xdotool key Tab Tab Tab && sleep 1 && xdotool type YOUR_MT5_LOGIN && sleep 1 && xdotool key Tab && sleep 1 && xdotool type YOUR_MT5_PASSWORD && sleep 1 && xdotool key Tab && sleep 1 && xdotool type YOUR_MT5_SERVER && sleep 1 && xdotool key Return'"

# 6. Test connection
sg docker -c "docker exec --user abc mt5-mcp bash -c 'python3 -c \"from mt5linux import MetaTrader5; mt5=MetaTrader5(host=\\\"127.0.0.1\\\",port=8001); i=mt5.initialize(); print(\\\"Init=\\\"+str(i)); info=mt5.account_info(); print(\\\"Balance=\\\"+str(info.balance)) if info else print(\\\"No info\\\"); mt5.shutdown()\"'"
```

## xdotool Login Automation
MT5 requires GUI login at least once. On headless Linux, use xdotool:
- `xdotool search --name Login windowactivate` — focus login dialog
- `Tab Tab Tab` — skip to login field (3 tabs from default)
- `type YOUR_MT5_LOGIN` → `Tab` → `type YOUR_MT5_PASSWORD` → `Tab` → `type YOUR_MT5_SERVER` → `Return`
- After login, window title changes to "YOUR_MT5_LOGIN - YOUR_MT5_SERVER: Demo Account - Netting"
- ⚠️ Password contains special chars (`[`) — if `xdotool type` fails, write a Python script to a file (do NOT use `-c`), load creds from `.env` via `os.getenv()`

## Known Issues & Workarounds

| Issue | Cause | Workaround |
|-------|-------|------------|
| `SystemFunction036` | Wine 11.0 bug | Use embedded Python 3.12 (not 3.9 32-bit installer) |
| `Authorization failed` (-6) | Terminal already logged in via auto-login | Login via xdotool first, then `mt5.initialize()` without params |
| `Authorization failed` + "Invalid account" (repeated) | **IP-based security lockout** — FBS returns same error for wrong creds AND IP block. Do NOT keep retrying — makes lockout worse. | Stop container, change IP (router restart / VPN), or wait 12-24h. See `references/ip-lockout-diagnosis.md` |
| `No IPC connection` (-10004) | mt5linux server not running or terminal not started | Start mt5linux server + terminal first |
| MCP Server fails | Python API + Wine 11.0 incompatibility | Patch MCP to use mt5linux client (native Python) |
| mt5linux server stops | wineserver killed | Restart mt5linux server after terminal restart |
| Port 8001 not accessible from host | Container only publishes 5900 + 8000; 8001 is internal-only | Either: (a) run everything via `docker exec`, (b) recreate container with `-p 8001:8001`, or (c) use MCP Server via stdio + docker exec |
| `numpy.core.multiarray failed` | numpy version mismatch in Wine Python | Downgrade numpy to 1.24.4 in Wine Python |
| Docker permission denied | User not in docker group | Use `sg docker -c "..."` or `sudo usermod -aG docker your_username` |
| Process leak (8× terminal + 12× python) | Container restart loop / auto-login retry | `docker restart mt5-mcp` to clean up. Prevent by stopping container during IP lockout |
| `symbol_info_tick("XAUUSD")` returns None | FBS demo account may use **`XAUUSDc`** (cent suffix), not `XAUUSD`. Only 57 symbols available. | Use `mt5.symbols_total()` + `mt5.symbols_get()` to list available. Set `MT5_SYMBOL=XAUUSDc` in `.env`. |
| Balance shows "EUC" not "USD" | FBS demo accounts use EUC (FBS internal credit currency), not real USD. 10,000 EUC = demo credits. | Normal for FBS demo. Does not affect trading or lot calculations. |
| Auto-login spam on container start | MT5 terminal auto-retries login every restart, worsening IP lockout | `docker stop mt5-mcp` immediately when lockout suspected |

## 🔴 Login Failure Diagnosis — Critical

When MT5 returns `Authorization failed (-6)` or "Invalid account", **do NOT immediately assume account expiry**. Follow this diagnostic order:

1. **Check MT5 logs** for last successful login: timestamp + IP address
2. **Compare IPs**: Did the container's external IP change? (ISP dynamic IP)
3. **Count failed attempts**: If >5 failures from same IP → likely IP lockout
4. **STOP the container immediately** if lockout suspected — auto-login retries make it worse
5. **Resolve by**: (a) change external IP, (b) wait 12-24h for auto-unlock, (c) contact FBS support

**FBS-specific behavior:** FBS/Tradestone returns "Invalid account" for BOTH wrong credentials AND IP-based blocks. They do NOT send distinct "locked" or "too many attempts" messages. Only way to tell: check if it worked recently from a different IP.

See `references/ip-lockout-diagnosis.md` for full session walkthrough.

**Fastest lockout bypass:** Create a NEW demo account (via FBS app/portal). New account = new server-side state, bypasses account-level lockout instantly. Works even from same IP (IP block is less common than account-level block). Update `.env` with new creds, restart container, login once. This saved a full day vs waiting 24h.

**Password with special chars:** Passwords containing `: [ ] $ \` etc. break across the `sg → docker → bash → wine → python` shell stack. MUST write Python script to a FILE, not use `-c`. See `references/password-special-chars.md`.

## ⚠️ What NOT to Do
- ❌ Do NOT upgrade Wine to 11.0 (breaks Python API with `SystemFunction036`)
- ❌ Do NOT delete `/config/.wine` (MT5 is installed there)
- ❌ Do NOT replace `ucrtbase.dll` (breaks Wine prefix irreparably)
- ❌ Do NOT use `wineboot -u` after Wine upgrade
- ❌ Do NOT use Python installer .exe in Wine 11.0 (SystemFunction036)
- ❌ Do NOT run MCP Server in Wine Python (use native Python + mt5linux)

## Best Config (Cent Account)
- `POSITION_SIZE_PERCENT = 17.0`
- `MAX_LOT_SIZE = 999.0` (Dynamic — no hard cap)
- Drawdown Guard: DD>30%→10%, DD>50%→5%
- CEO confidence multiplier: 2x/3x
- Backtest 24mo: $100→$7,637 (+7,537%), avg $359/mo
- 85 cent lots = 0.85 standard lots

## ✅ Working Setup (FULLY OPERATIONAL)

The MT5 live trading system is **now fully operational**. All components work end-to-end. This is the confirmed working method:

1. **Docker container `mt5-mcp` running** — `gmag11/metatrader5_vnc` image running MT5 in Wine 11.0. Check with: `sg docker -c "docker ps | grep mt5-mcp"`
2. **MT5 terminal auto-starts with container** — `terminal64.exe` launches automatically on container start. Container must be running before any MT5 operation.
3. **MCP Server via stdio + docker exec** — FastMCP 3.4.2 server runs native Linux Python, connects to Wine Python via mt5linux bridge (RPyC :8001). All MT5 API calls go: native Python → mt5linux client → RPyC → Wine Python → MT5.
4. **`.env` is single source of truth for credentials** — All credentials live ONLY in `/home/your_username/your_project_dir/.env` (`MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`). All Python code reads via `os.getenv()` — never hardcode credentials.
5. **Login confirmed working** — if your first demo account gets IP-locked out, create a new demo account in your broker's portal; a fresh account bypasses the account-level lockout instantly (see `references/ip-lockout-diagnosis.md`).
6. **XAUUSDc trading available** — Symbol is `XAUUSDc` (NOT `XAUUSD` or `GOLD`). Account has 57 symbols total; XAUUSDc is the gold symbol.
7. **Test command that works** — verify the full pipeline with:

```bash
# Quick connection test (creds from .env)
sg docker -c "docker exec --user abc mt5-mcp bash -c 'python3 -c \"from mt5linux import MetaTrader5; mt5=MetaTrader5(host=\\\"127.0.0.1\\\",port=8001); i=mt5.initialize(); print(\\\"Init=\\\"+str(i)); info=mt5.account_info(); print(\\\"Balance=\\\"+str(info.balance), \\\"Currency=\\\"+str(info.currency)) if info else print(\\\"No info\\\"); mt5.shutdown()\"'"

# Verify XAUUSDc symbol
sg docker -c "docker exec --user abc mt5-mcp bash -c 'python3 -c \"from mt5linux import MetaTrader5; mt5=MetaTrader5(host=\\\"127.0.0.1\\\",port=8001); mt5.initialize(); s=mt5.symbol_info(\\\"XAUUSDc\\\"); print(\\\"XAUUSDc bid=\\\"+str(s.bid)) if s else print(\\\"NOT FOUND\\\"); mt5.shutdown()\"'"
```

**Key lessons learned:**
- IP lockout from FBS: when login fails repeatedly, FBS returns "Invalid account" for BOTH wrong creds AND IP blocks. Creating a NEW demo account bypasses account-level lockout (but IP itself must not be blocked).
- Password with special chars (`[`) requires writing Python to a FILE, not using `-c` on the command line, to avoid shell escaping.
- Account details: **10,000 EUC balance, EUC currency, 1:500 leverage, XAUUSDc symbol.**