#!/bin/bash
# WiFi Watchdog: detects Wi-Fi connection drops, auto-recovers via escalation steps,
# and optionally sends status alerts via Telegram bot webhook.
#
# Recommended deployment via user crontab:
#   * * * * * /path/to/wifi-watchdog.sh >/dev/null 2>&1

set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

DIR="${WATCHDOG_STATE_DIR:-$HOME/.local/state/wifi-watchdog}"
mkdir -p "$DIR"
STATE_FILE="$DIR/state"        # up | down
LEVEL_FILE="$DIR/level"        # 0..3 escalation step
EPISODE_FILE="$DIR/episode"    # epoch when current down episode started
LAST_NOTIFY="$DIR/last_notify"
LOG="${WATCHDOG_LOG:-$HOME/wifi-watchdog.log}"

log() { printf '%s %s\n' "$(date '+%F %T')" "$*" >> "$LOG"; }

# Skip during first 2 minutes after boot while NetworkManager initializes
read -r UP _ < /proc/uptime
UP=${UP%.*}
[ "$UP" -lt 120 ] && exit 0

# Load Telegram credentials from .env if present
ENV_FILE="${ENV_FILE:-$HOME/.env}"
[ -f "$ENV_FILE" ] && . "$ENV_FILE"

TOKEN="${TELEGRAM_BOT_TOKEN:-}"
CHAT="${TELEGRAM_CHAT_ID:-${TELEGRAM_HOME_CHANNEL:-}}"
HOST_LABEL="$(hostname 2>/dev/null || echo 'MediaServer')"

if [ -z "$TOKEN" ] || [ -z "$CHAT" ]; then
  log "Telegram credentials not set. Running in local-only recovery mode."
fi

notify() {
  local msg="$1"
  local now last
  now=$(date +%s)
  if [ -f "$LAST_NOTIFY" ]; then
    last=$(cat "$LAST_NOTIFY" 2>/dev/null || echo 0)
    [ $((now - last)) -lt 600 ] && return   # 10-minute cooldown to prevent notification loops
  fi
  if [ -n "$TOKEN" ] && [ -n "$CHAT" ]; then
    curl -s -m 10 -X POST "https://api.telegram.org/bot${TOKEN}/sendMessage" \
      --data-urlencode "chat_id=${CHAT}" --data-urlencode "text=${msg}" >/dev/null 2>&1 || true
  fi
  echo "$now" > "$LAST_NOTIFY"
  log "notify: $msg"
}

eth_ok() { nmcli -t -f DEVICE,STATE device status 2>/dev/null | grep -q '^eth0:connected'; }

wifi_up() {
  [ "$(nmcli -t -f WIFI radio 2>/dev/null)" = enabled ] || return 1
  nmcli -t -f DEVICE,STATE device status 2>/dev/null | grep -q '^wlan0:connected' || return 1
  
  # Probe default gateway or reliable DNS server
  local target="${GATEWAY_IP:-1.1.1.1}"
  ping -c1 -W2 "$target" >/dev/null 2>&1 || return 1
  return 0
}

# First run: arm and log initial state
if [ ! -f "$STATE_FILE" ]; then
  echo up > "$STATE_FILE"
  echo 0 > "$LEVEL_FILE"
  log "watchdog armed"
  if ! eth_ok && wifi_up; then
    notify "🛜 WiFi watchdog armed on ${HOST_LABEL}. Monitoring network connectivity."
  fi
  exit 0
fi

PREV=$(cat "$STATE_FILE" 2>/dev/null || echo up)

# Ethernet connected: Wi-Fi recovery not required
if eth_ok; then
  if [ "$PREV" = down ]; then
    notify "🛜 ${HOST_LABEL} Wi-Fi was down, but Ethernet is active."
  fi
  echo up > "$STATE_FILE"
  echo 0 > "$LEVEL_FILE"
  exit 0
fi

# Healthy Wi-Fi connection
if wifi_up; then
  if [ "$PREV" = down ]; then
    notify "✅ ${HOST_LABEL} Wi-Fi connection recovered."
    log "recovered"
  fi
  echo up > "$STATE_FILE"
  echo 0 > "$LEVEL_FILE"
  exit 0
fi

# Wi-Fi is down: trigger escalation ladder
NOW=$(date +%s)
if [ "$PREV" != down ]; then
  echo down > "$STATE_FILE"
  echo "$NOW" > "$EPISODE_FILE"
  echo 0 > "$LEVEL_FILE"
  notify "⚠️ ${HOST_LABEL} Wi-Fi dropped. Initiating automatic recovery ladder..."
  log "wifi down detected"
fi

LVL=$(cat "$LEVEL_FILE" 2>/dev/null || echo 0)
EP_START=$(cat "$EPISODE_FILE" 2>/dev/null || echo "$NOW")

# Escalation Ladder:
# Level 0: Quick reconnect
# Level 1: Radio power-cycle
# Level 2: rfkill unblock
# Level 3: NetworkManager service restart (if sudo permissions configured)
case "$LVL" in
  0) nmcli device connect wlan0 >/dev/null 2>&1 || true
     sleep 5 ;;
  1) nmcli radio wifi off >/dev/null 2>&1
     sleep 3
     nmcli radio wifi on >/dev/null 2>&1
     sleep 8 ;;
  2) rfkill list wifi 2>/dev/null | grep -q 'Soft blocked: yes' && rfkill unblock wifi || true
     sleep 5 ;;
  3) if [ $((NOW - EP_START)) -gt 120 ]; then
       notify "🔧 ${HOST_LABEL} Wi-Fi remaining down. Restarting NetworkManager daemon..."
       sudo -n systemctl restart NetworkManager >/dev/null 2>&1 || true
     fi
     sleep 10 ;;
esac

if wifi_up; then
  notify "✅ ${HOST_LABEL} Wi-Fi recovered after level $LVL recovery step."
  echo up > "$STATE_FILE"
  echo 0 > "$LEVEL_FILE"
  log "recovered after level $LVL"
else
  if [ "$LVL" -lt 3 ]; then
    echo $((LVL + 1)) > "$LEVEL_FILE"
  else
    notify "🚨 ${HOST_LABEL} Wi-Fi still unreachable after full recovery ladder."
  fi
  log "still down (level $LVL)"
fi
