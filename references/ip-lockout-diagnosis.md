# MT5 IP-Based Security Lockout — Diagnosis Walkthrough

## Session: 2026-07-05

## Symptom
MT5 login returns `Authorization failed (-6)` / "Invalid account" — identical to wrong credentials error.

## Root Cause
**FBS server IP-based security lockout.** After multiple login attempts from a flagged IP, FBS blocks that IP and returns "Invalid account" regardless of correct credentials.

## Key Discovery: FBS Does Not Differentiate Error Messages

FBS/Tradestone servers return the **same error string "Invalid account"** for:
1. Wrong login/password
2. IP-based brute-force lockout
3. (Possibly) expired/disabled accounts

This is **unique to FBS** — other brokers typically return "too many attempts" or "temporarily locked" for IP blocks. FBS gives no distinct signal.

## Diagnostic Procedure

### Step 1: Read MT5 Logs (Do NOT attempt login!)
```bash
# Find log files in container
sg docker -c "docker exec --user abc mt5-mcp find /config/.wine -path '*/logs/*' -name '*.log' -mtime -2 2>/dev/null"

# Read latest log (UTF-16 encoded)
sg docker -c "docker exec --user abc mt5-mcp bash -c 'cat /config/.wine/drive_c/Users/abc/AppData/Roaming/MetaQuotes/Terminal/*/logs/20260705.log | iconv -f UTF-16 -t UTF-8 2>/dev/null | tail -50'"
```

### Step 2: Look for Pattern in Logs
- ✅ **Successful login** — note timestamp + IP: `"previous successful authorization performed from X.X.X.X"`
- ❌ **Failed logins** — count consecutive failures from same IP
- If success happened recently (days, not months) → **account is NOT expired**

### Step 3: Check Current Container IP
```bash
sg docker -c "docker exec mt5-mcp curl -s ifconfig.me 2>/dev/null"
# or
sg docker -c "docker exec mt5-mcp bash -c 'wget -qO- ifconfig.me 2>/dev/null'"
```

### Step 4: Compare IPs
- **Success IP** (from logs) vs **Current IP** (from container)
- If different → IP changed (ISP dynamic IP, VPN reconnect, etc.)
- FBS locked the NEW IP after detecting multiple attempts

## This Session's Evidence
| Item | Value |
|------|-------|
| Last successful login | Jul 4, 18:26:26 UTC |
| Success IP | `YOUR_PUBLIC_IP` |
| Failed attempts | 16 total (15 on Jul 4 + 1 on Jul 5) |
| Failure IP | `YOUR_PUBLIC_IP` (container current) |
| Error code | `(-6, 'Terminal: Authorization failed')` |
| Log message | `'YOUR_MT5_LOGIN': authorization on YOUR_MT5_SERVER failed (Invalid account)` |
| Account deleted during session | `FBS-Real / YOUR_MT5_LOGIN` (not the demo account) |

## Resolution Options (in priority order)

1. **Change external IP** — restart router, switch network, or use VPN
   - Then attempt login **once** to verify
2. **Stop container and wait 12-24h** — FBS auto-unlocks after cooldown
   ```bash
   sg docker -c "docker stop mt5-mcp"
   ```
3. **Contact FBS Support** — live chat at FBS portal, request IP unblock

## ⚠️ Critical: Stop Auto-Login Loop

The Docker container's startup script automatically attempts MT5 login. During a lockout, this **repeatedly triggers failed attempts** and extends the lockout window.

**Immediate action when lockout suspected:**
```bash
sg docker -c "docker stop mt5-mcp"
```

Do NOT restart the container until the lockout is resolved (new IP or cooldown period elapsed).

## Additional Findings

### Server List
- MT5 stores servers in encrypted `servers.dat` — cannot read as plaintext
- No `.srv` files found (MT5 portable mode)
- Server name resolves via MetaQuotes access-point system (`access.metatrader5.com`), not standard DNS

### Process Leak
- Container restart loop caused 8× `terminal64.exe` + 12× `python.exe -m mt5linux` processes
- Each python instance ~187MB RAM
- Fix: `docker restart mt5-mcp` (clean restart clears zombies)

### Port 8001 (mt5linux RPyC)
- LISTEN inside container on `0.0.0.0:8001`
- NOT published to host (`docker port mt5-mcp` shows only 5900 + 8000)
- Scripts running from host via `mt5linux.MetaTrader5(host='localhost', port=8001)` will get `ConnectionRefusedError`
- Solutions:
  - (a) Run all MT5 scripts via `docker exec` (recommended)
  - (b) Recreate container with `-p 8001:8001`
  - (c) Use MCP Server via stdio + docker exec (FastMCP works this way)

### MCP Server Location
- Host: `/home/your_username/mcp-metatrader5-server/src/mcp_mt5/main.py` (1791 lines, FastMCP 3.4.2)
- Container: `/opt/mcp-mt5/src/mcp_mt5/main.py` (copied into container)
- Server starts fine via stdio + docker exec — problem is only at login step
