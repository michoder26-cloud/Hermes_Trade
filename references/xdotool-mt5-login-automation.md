# xdotool MT5 Login Automation

## How It Works
MT5 requires GUI login at least once before Python API can connect.
On headless Linux (no physical monitor), use xdotool to automate the login dialog.

## Prerequisites
- Xvfb or Xvnc running on display :1
- xdotool installed in container
- MT5 terminal64.exe running

## Login Sequence
```bash
# Focus login dialog
DISPLAY=:1 xdotool search --name Login windowactivate

# Wait for dialog to appear
sleep 2

# Navigate to login field (3 Tab presses from default focus)
DISPLAY=:1 xdotool key Tab Tab Tab
sleep 1

# Type login number
DISPLAY=:1 xdotool type YOUR_MT5_LOGIN
sleep 1

# Tab to password field
DISPLAY=:1 xdotool key Tab
sleep 1

# Type password
DISPLAY=:1 xdotool type YOUR_MT5_PASSWORD
sleep 1

# Tab to server field
DISPLAY=:1 xdotool key Tab
sleep 1

# Type server name
DISPLAY=:1 xdotool type YOUR_MT5_SERVER   # e.g. FBSTradestone-Demo, Exness-Real
sleep 1

# Submit
DISPLAY=:1 xdotool key Return
```

## Verification
After login, window title changes to:
"YOUR_MT5_LOGIN - YOUR_MT5_SERVER: Demo Account - Netting - <Broker>"

Check with:
```bash
DISPLAY=:1 xdotool search --name MetaTrader getwindowname
```

## Known Issues
- If terminal auto-logs in via registry, login dialog won't appear
- Clear registry: `wine reg delete "HKEY_CURRENT_USER\\Software\\MetaQuotes" /f`
- xdotool may fail with `BadWindow` error if no window manager is running
- After restart, need to clear registry + restart terminal to get login dialog back

## Portable Mode
Starting MT5 with `/portable` flag prevents auto-login from saved credentials:
```bash
wine "C:\\Program Files\\MetaTrader 5\\terminal64.exe" /portable
```
This forces the login dialog to appear every time.