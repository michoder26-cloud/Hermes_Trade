#!/bin/bash
# Claw Trade Auto-Start — robust recovery

LOGFILE="/home/tktf/Claw_Trade/bot_startup.log"
echo "$(date): === Claw Trade Auto-Start ===" | tee -a $LOGFILE

# 1. Docker container
if ! sg docker -c "docker ps" | grep -q mt5-mcp; then
    echo "$(date): Starting Docker container..." | tee -a $LOGFILE
    sg docker -c "docker start mt5-mcp" || true
    sleep 20
fi

# 2. mt5linux bridge — retry up to 3 times
for i in 1 2 3; do
    BRIDGE=$(sg docker -c "docker exec --user abc mt5-mcp bash -c 'ss -tlnp | grep 8001'" 2>/dev/null)
    if [ -n "$BRIDGE" ]; then
        echo "$(date): mt5linux bridge already running" | tee -a $LOGFILE
        break
    fi
    echo "$(date): Starting mt5linux bridge (attempt $i)..." | tee -a $LOGFILE
    sg docker -c "docker exec --user abc -d mt5-mcp bash -c 'export WINEPREFIX=/config/.wine && wine /config/.wine/drive_c/Python312/python.exe -m mt5linux --host 0.0.0.0 --port 8001'" || true
    sleep 10
done

# 3. Verify bridge is up
BRIDGE=$(sg docker -c "docker exec --user abc mt5-mcp bash -c 'ss -tlnp | grep 8001'" 2>/dev/null)
if [ -z "$BRIDGE" ]; then
    echo "$(date): ❌ mt5linux bridge failed to start after 3 attempts" | tee -a $LOGFILE
    exit 1
fi

# 4. Wait for MT5 terminal
echo "$(date): Waiting for MT5 terminal..." | tee -a $LOGFILE
sleep 15

# 5. Start bot
cd /home/tktf/Claw_Trade
echo "$(date): Starting bot (paper trading mode)..." | tee -a $LOGFILE
exec /home/tktf/Claw_Trade/venv/bin/python3 main.py paper 2>&1 | tee -a $LOGFILE
