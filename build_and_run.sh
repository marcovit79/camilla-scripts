#!/bin/bash

export BIND_HOST="127.0.0.1"
WEBDAV_URL="http://127.0.0.1:8080/webdav/"
DOWNLOADS_DIR="$(pwd)/downloads"

# Load COMPOSE_CMD from .env if not already set in the environment
if [ -z "${COMPOSE_CMD+x}" ] && [ -f ".env" ]; then
  COMPOSE_CMD=$(grep -E '^[[:space:]]*COMPOSE_CMD=' .env | tail -n 1 | sed -E 's/^[[:space:]]*COMPOSE_CMD=//; s/\r$//; s/^[[:space:]]+|[[:space:]]+$//g; s/^["'\'']|["'\'']$//g; s/^[[:space:]]+|[[:space:]]+$//g')
fi
COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"

# Load COMPOSE_PROFILES from .env if not already set in the environment
if [ -z "${COMPOSE_PROFILES+x}" ] && [ -f ".env" ]; then
  COMPOSE_PROFILES=$(grep -E '^[[:space:]]*COMPOSE_PROFILES=' .env | tail -n 1 | sed -E 's/^[[:space:]]*COMPOSE_PROFILES=//; s/^["'\'']|["'\'']$//g; s/[[:space:]]+//g')
fi

# Load WEBDAV_SYNC from .env if not already set in the environment
if [ -z "${WEBDAV_SYNC+x}" ] && [ -f ".env" ]; then
  WEBDAV_SYNC=$(grep -E '^[[:space:]]*WEBDAV_SYNC=' .env | tail -n 1 | sed -E 's/^[[:space:]]*WEBDAV_SYNC=//; s/\r$//; s/^[[:space:]]+|[[:space:]]+$//g; s/^["'\'']|["'\'']$//g; s/^[[:space:]]+|[[:space:]]+$//g')
fi
WEBDAV_SYNC="${WEBDAV_SYNC:-false}"

# Resolve services from COMPOSE_PROFILES so older podman-compose versions (< 1.1)
# that ignore Compose profiles behave consistently with Docker Compose.
SERVICES=(front-end mex-puppet)
if [[ ",${COMPOSE_PROFILES:-}," == *",analytic,"* || ",${COMPOSE_PROFILES:-}," == *",*,"* ]]; then
  SERVICES+=(csv-db)
  echo "Profile 'analytic' enabled (services: ${SERVICES[*]})"
else
  echo "Profile 'analytic' disabled (services: ${SERVICES[*]})"
fi

if [[ "${WEBDAV_SYNC,,}" == "true" ]] && ! command -v rclone >/dev/null 2>&1; then
  echo "Error: WEBDAV_SYNC=true is set, but 'rclone' was not found in PATH." >&2
  exit 1
fi

echo "Building the Docker Compose images..."
$COMPOSE_CMD build "${SERVICES[@]}"

SYNC_PID=""
if [[ "${WEBDAV_SYNC,,}" == "true" ]]; then
  mkdir -p "$DOWNLOADS_DIR"
  echo "Starting background WebDAV sync to $DOWNLOADS_DIR..."
  (
    while true; do
      rclone copy --webdav-url="$WEBDAV_URL" \
        :webdav: "$DOWNLOADS_DIR" 2>/dev/null
      sleep 5
    done
  ) &
  SYNC_PID=$!
else
  echo "WebDAV sync disabled (set WEBDAV_SYNC=true in .env to enable rclone sync)"
fi

cleanup() {
  trap - EXIT INT TERM
  if [ -n "${SYNC_PID:-}" ]; then
    echo "Stopping WebDAV sync (PID $SYNC_PID) and containers..."
    kill "$SYNC_PID" 2>/dev/null
  else
    echo "Stopping containers..."
  fi
  $COMPOSE_CMD down
}

# Ensure the background sync loop (if active) and containers are stopped on exit
trap cleanup EXIT INT TERM

echo "Running the services with Docker Compose..."
$COMPOSE_CMD up "${SERVICES[@]}"


