#!/bin/bash
# Claw Trade Watchdog — runs every 15 min via systemd timer
# Checks bot health and auto-recovers

LOG="/home/tktf/Claw_Trade/watchdog.log"

echo "$(date): 🔍 Watchdog check" >> $LOG

# 1. Check Docker
if ! docker ps | grep -q mt5-mcp; then
    echo "$(date): 🔄 Docker container down — starting..." >> $LOG
    docker start mt5-mcp
    sleep 20
fi

# 2. Check mt5linux bridge
BRIDGE=$(docker exec --user abc mt5-mcp bash -c 'ss -tlnp | grep 8001' 2>/dev/null)
if [ -z "$BRIDGE" ]; then
    echo "$(date): 🔄 mt5linux bridge down — starting..." >> $LOG
    for i in 1 2 3; do
        docker exec --user abc -d mt5-mcp bash -c 'export WINEPREFIX=/config/.wine && wine /config/.wine/drive_c/Python312/python.exe -m mt5linux --host 0.0.0.0 --port 8001' 2>/dev/null
        sleep 10
        if docker exec --user abc mt5-mcp bash -c 'ss -tlnp | grep 8001' 2>/dev/null; then
            echo "$(date): ✅ Bridge started (attempt $i)" >> $LOG
            break
        fi
    done
fi

# 3. Check bot process
if ! systemctl is-active --quiet claw-trade; then
    echo "$(date): 🔄 Bot down — restarting..." >> $LOG
    systemctl restart claw-trade
    sleep 10
fi

# 4. Check for errors in last 30 min
ERRORS=$(tail -300 /home/tktf/Claw_Trade/bot.log 2>/dev/null | grep -c "Error in trading loop")
if [ "$ERRORS" -gt 0 ]; then
    echo "$(date): ⚠️ $ERRORS errors in bot.log" >> $LOG
fi

# 5. Check if bot is analyzing (not stuck)
LAST_ANALYSIS=$(grep "Analysis Time" /home/tktf/Claw_Trade/bot.log 2>/dev/null | tail -1)
echo "$(date): Last analysis: ${LAST_ANALYSIS:-NONE}" >> $LOG

echo "$(date): ✅ Watchdog done" >> $LOG
