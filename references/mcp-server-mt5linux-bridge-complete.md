# MCP Server + mt5linux Bridge — Full Patch Session (2026-07-04)

## Goal
Make MCP Server (Qoyyuum/mcp-metatrader5-server) work on Linux by replacing direct `import MetaTrader5` with mt5linux client.

## Root Cause (Confirmed via Research)
- MCP Server does `import MetaTrader5 as mt5` directly — Windows-only
- On Linux, MT5 runs in Wine, Python API must run in Wine too
- Wine 11.0 has `SystemFunction036` bug that breaks ALL Python in Wine
- **Solution:** Run MCP Server in native Linux Python, use mt5linux client to bridge to Wine Python via RPyC

## Patches Applied

### 1. Replace import in main.py
```python
# OLD:
import MetaTrader5 as mt5

# NEW:
from mt5linux import MetaTrader5 as _MT5Client
_MT5_HOST = "127.0.0.1"
_MT5_PORT = 8001
_mt5_client = None

def _get_mt5():
    global _mt5_client
    if _mt5_client is None:
        _mt5_client = _MT5Client(host=_MT5_HOST, port=_MT5_PORT)
    return _mt5_client

# Create wrapper module with all functions
import types
_mt5 = types.ModuleType("mt5")
_mt5.initialize = _initialize  # delegates to mt5linux client
_mt5.account_info = _account_info
_mt5.order_send = _order_send
# ... etc
mt5 = _mt5
```

### 2. Add MT5 Constants
The wrapper module needs ALL constants that MCP Server uses:
- TIMEFRAME_M1 through TIMEFRAME_MN1
- ORDER_TYPE_BUY, ORDER_TYPE_SELL, etc.
- TRADE_ACTION_DEAL, TRADE_ACTION_PENDING
- ORDER_FILLING_FOK, ORDER_FILLING_IOC
- SYMBOL_TRADE_MODE constants
- ACCOUNT_MARGIN_MODE constants

### 3. Fix initialize function
```python
def initialize(path="", login=0, password="", server=""):
    # First try no-params (connect to running terminal)
    if mt5.initialize():
        info = mt5.account_info()
        if info:
            return True  # Already logged in
        if login and password and server:
            mt5.login(login=login, password=password, server=server)
        return True
    # Then try with login params
    if login and password and server:
        return mt5.initialize(login=login, password=password, server=server)
    # Then try with path
    if path:
        return mt5.initialize(path=path)
    return False
```

## What Still Needs to Be Done
1. **Complete all MT5 constants** in wrapper module (some may be missing)
2. **Run MCP Server with venv Python** that has mt5linux + rpyc + pandas:
   ```bash
   /opt/mcp-mt5/venv/bin/python -c "import sys; sys.path.insert(0, '/opt/mcp-mt5/src'); from mcp_mt5 import main; main()"
   ```
3. **Copy mt5linux + rpyc packages** to venv site-packages (done via `cp -r`)
4. **Test full flow:** initialize → get_account_info → order_send
5. **Update Hermes config.yaml** to use venv Python instead of Wine Python

## Docker Port Issue
Container `mt5-mcp` was created without port 8001 mapped to host.
- `docker inspect mt5-mcp --format '{{json .HostConfig.PortBindings}}'` shows only 5900 and 8000
- Need to recreate container with `docker compose up -d` (compose file has 8001)
- OR connect from inside container only (host can't reach port 8001)

## Key Lesson
**MCP Server on Linux = native Python + mt5linux client → RPyC → Wine Python + MT5 API**
Not: Wine Python + MT5 API directly (broken by Wine 11.0 bug)