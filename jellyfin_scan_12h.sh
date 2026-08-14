#!/bin/bash
# Jellyfin periodic library refresh script.
# Authenticates against Jellyfin API or uses API token to trigger a library scan.
set -euo pipefail

JELLYFIN_URL="${JELLYFIN_URL:-http://127.0.0.1:8096}"
JELLYFIN_USER="${JELLYFIN_USER:-}"
JELLYFIN_PASSWORD="${JELLYFIN_PASSWORD:-}"
JELLYFIN_API_KEY="${JELLYFIN_API_KEY:-}"

# Load credentials from .env if present
if [ -f "$HOME/.env" ]; then
  # shellcheck disable=SC1091
  . "$HOME/.env"
fi

TOKEN=""

if [ -n "$JELLYFIN_API_KEY" ]; then
  TOKEN="$JELLYFIN_API_KEY"
elif [ -n "$JELLYFIN_USER" ] && [ -n "$JELLYFIN_PASSWORD" ]; then
  AUTH_PAYLOAD=$(printf '{"Username":"%s","Pw":"%s"}' "$JELLYFIN_USER" "$JELLYFIN_PASSWORD")
  TOKEN=$(curl -s -X POST "${JELLYFIN_URL}/Users/AuthenticateByName" \
    -H 'X-Emby-Authorization: MediaBrowser Client="MediaAutomationScan", Device="Server", DeviceId="media-scan-worker", Version="1.0.0"' \
    -H 'Content-Type: application/json' \
    -d "$AUTH_PAYLOAD" \
    | python3 -c 'import sys, json; print(json.load(sys.stdin).get("AccessToken", ""))' 2>/dev/null || true)
fi

if [ -z "$TOKEN" ]; then
  echo "[!] Jellyfin scan error: Authentication failed or credentials not configured."
  echo "    Set JELLYFIN_API_KEY or JELLYFIN_USER and JELLYFIN_PASSWORD in environment."
  exit 1
fi

HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST "${JELLYFIN_URL}/Library/Refresh" -H "X-Emby-Token: $TOKEN")

if [ "$HTTP_CODE" != "204" ] && [ "$HTTP_CODE" != "200" ]; then
  echo "[!] Jellyfin library refresh failed with HTTP status: $HTTP_CODE"
  exit 1
fi

echo "[✓] Jellyfin library refresh triggered successfully."
exit 0
