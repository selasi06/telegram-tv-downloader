#!/bin/bash
# Download progress checker: reports staging stats, live speed, and time window countdown.
set -u

STAGING="${STAGING_DIR:-$HOME/Videos/Staging}"
CUTOFF_TIME="${CUTOFF_TIME:-04:59}"

TOTAL="0"
FILE_COUNT=0
ACTIVE_NAME="None"
ACTIVE_MB=0

if [ -d "$STAGING" ]; then
    TOTAL=$(du -sh "$STAGING" 2>/dev/null | awk '{print $1}')
    FILE_COUNT=$(ls -1 "$STAGING"/*.mkv "$STAGING"/*.mp4 2>/dev/null | wc -l)
    ACTIVE=$(ls -t "$STAGING"/*.mkv "$STAGING"/*.mp4 2>/dev/null | head -1)
    if [ -n "$ACTIVE" ] && [ -f "$ACTIVE" ]; then
        ACTIVE_NAME=$(basename "$ACTIVE" 2>/dev/null | cut -c1-50)
        ACTIVE_SIZE=$(stat -c%s "$ACTIVE" 2>/dev/null || echo 0)
        ACTIVE_MB=$((ACTIVE_SIZE / 1024 / 1024))
    fi
fi

# Extract live speed and percentage from active process stdout
DL_PID=$(pgrep -f "telegram_series_downloader" | head -1 || true)
LATEST=""
if [ -n "$DL_PID" ]; then
    LATEST=$(cat /proc/$DL_PID/fd/1 2>/dev/null | grep -oP 'Speed: [\d.]+ MB/s \| [\d.]+/[\d.]+ MB \(\d+%\)' | tail -1 || true)
fi

# Calculate time window countdown (e.g. midnight bundle cutoff at 04:59 AM)
CUTOFF=$(date -d "$CUTOFF_TIME" +%s 2>/dev/null || echo 0)
NOW=$(date +%s)
MINS_LEFT=$(( (CUTOFF - NOW) / 60 ))
if [ "$MINS_LEFT" -lt 0 ]; then
    MINS_LEFT=0
fi

echo "=========================================="
echo "📥 Staged Data: $TOTAL ($FILE_COUNT files)"
echo "⬇️ Current File: $ACTIVE_NAME"
if [ -n "$LATEST" ]; then
    echo "📊 Live Stats: $LATEST"
else
    echo "📊 Downloaded: ${ACTIVE_MB} MB"
fi
echo "⏰ Time Window: ${MINS_LEFT} min left until ${CUTOFF_TIME}"
echo "=========================================="
