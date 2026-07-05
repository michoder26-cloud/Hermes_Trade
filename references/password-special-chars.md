# Handling Passwords with Special Characters in Docker+Wine+Python

## Problem

Passwords containing `:`, `[`, `]`, `$`, `` ` ``, `\`, `!`, etc. break when passed through the full shell stack:

```
sg docker -c "docker exec ... bash -c 'wine python.exe -c \"...\"'"
```

Layers: `sg` → `docker exec` → `bash -c` → `wine` → `python.exe -c`

Each layer does its own escaping. A password like `YOUR_MT5_PASSWORD` gets mangled by the time Python sees it.

Example: password `YOUR_MT5_PASSWORD` (len=8) may arrive as `09wpJ0` or `0\:9\[wpJ0` or truncated.

## Solution: Write Python Script to a FILE

**Never** pass passwords via `-c` command line. Instead:

### Step 1: Write script to a file on host
```python
# write to /tmp/mt5_script.py on host
script = '''
import MetaTrader5 as mt5
login = YOUR_MT5_LOGIN
password = "YOUR_MT5_PASSWORD"   # ← put your real password here
server = "YOUR_MT5_SERVER"        # ← e.g. "FBSTradestone-Demo", "Exness-Real", ...
ok = mt5.initialize(login=login, password=password, server=server)
print(f"result: {ok}")
'''
with open('/tmp/mt5_script.py', 'w') as f:
    f.write(script)
```

### Step 2: Copy into container
```bash
sg docker -c "docker cp /tmp/mt5_script.py mt5-mcp:/tmp/mt5_script.py"
sg docker -c "docker exec --user root mt5-mcp chown abc:abc /tmp/mt5_script.py"
```

### Step 3: Run the file
```bash
sg docker -c "docker exec --user abc mt5-mcp bash -c 'export WINEPREFIX=/config/.wine && wine /config/.wine/drive_c/Python312/python.exe /tmp/mt5_script.py'"
```

## Verification

Always verify the password length inside Python:
```python
print(f"password len: {len(password)}, repr: {repr(password)}")
```

## Rule of Thumb

If password contains ANY of: `: [ ] $ \` \\ ! { } ( ) < > | ; & *`
→ Write to file. Don't attempt shell escaping.
