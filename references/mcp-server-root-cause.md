# MCP Server Root Cause Analysis (2026-07-04)

## Question
Why does MCP Server + MT5 fail on our Linux machine when other Linux users can use it?

## Answer (from research)

### MCP Server is Windows-Only by Design
- `Qoyyuum/mcp-metatrader5-server` does `import MetaTrader5 as mt5` directly
- MetaTrader5 Python API uses Windows IPC to communicate with terminal64.exe
- This only works on native Windows or through Wine

### How Other Linux Users Make It Work
They use **mt5linux** (PyPI package) as a bridge:
```
Native Linux Python → RPyC (port 8001) → Wine Python → MetaTrader5 API → MT5
```
- MCP Server runs in **native Linux Python** (not Wine)
- mt5linux client connects to mt5linux server running in Wine
- mt5linux server runs MetaTrader5 API inside Wine where MT5 terminal lives

### Why Only Our Machine Fails
1. **We upgraded Wine 10.0 → 11.0** to fix `crealf` bug
2. **Wine 11.0 introduced `SystemFunction036` regression** — breaks ALL Python in Wine:
   - Python 3.9 32-bit: Fatal error `_Py_HashRandomization_Init`
   - Python 3.12 embedded: `mt5.initialize()` hangs or Authorization failed
   - Python 3.12 installer: Can't install at all
3. Wine 10.0 + Python 3.9 32-bit worked fine before the upgrade

### The Fix
**Option A (recommended):** Patch MCP Server to use mt5linux client
- Run MCP Server in native Python 3.11 (has mt5linux installed)
- Replace `import MetaTrader5 as mt5` with mt5linux wrapper
- Add all MT5 constants (TIMEFRAME, ORDER_TYPE, etc.) to wrapper
- Use venv at `/opt/mcp-mt5/venv/` (has pandas + mt5linux + rpyc)

**Option B (fallback):** Downgrade Wine back to 10.0
- `apt-get install winehq-stable=10.0.0.0~bookworm-1`
- Use Python 3.9 32-bit (worked before)
- But this reintroduces the `crealf` bug

### Key Lesson
**MCP Server on Linux = native Python + mt5linux client → RPyC → Wine Python + MT5 API**
NOT: Wine Python + MT5 API directly (broken by Wine 11.0 `SystemFunction036` bug)