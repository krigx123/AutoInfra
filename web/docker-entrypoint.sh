#!/bin/sh
# Start the standalone Next.js server with the backend address known only at run time.
# AUTOINFRA_API_URL (e.g. http://backend:8000) wins; otherwise AUTOINFRA_API_HOSTPORT (host:port, as
# Render's fromService "hostport" gives it) is turned into http://host:port.
set -eu
PLACEHOLDER="http://autoinfra-api-url.invalid:9"
API="${AUTOINFRA_API_URL:-}"
if [ -z "$API" ] && [ -n "${AUTOINFRA_API_HOSTPORT:-}" ]; then
  API="http://${AUTOINFRA_API_HOSTPORT}"
fi
if [ -z "$API" ]; then
  echo "[web] Set AUTOINFRA_API_URL (or AUTOINFRA_API_HOSTPORT) to the FastAPI service." >&2
  exit 1
fi
API="${API%/}"
# The /api/* rewrite and any server code that captured the URL at build time carry the placeholder.
grep -rlF "$PLACEHOLDER" /app/.next /app/server.js 2>/dev/null | while read -r f; do
  sed -i "s#${PLACEHOLDER}#${API}#g" "$f"
done
export AUTOINFRA_API_URL="$API"
echo "[web] API at ${API}; listening on ${HOSTNAME:-0.0.0.0}:${PORT:-3000}"
exec node server.js
