#!/bin/bash

export BIND_HOST="127.0.0.1"
WEBDAV_URL="http://127.0.0.1:8080/webdav/"
DOWNLOADS_DIR="$(pwd)/downloads"

mkdir -p "$DOWNLOADS_DIR"

# Load COMPOSE_CMD from .env if not already set in the environment
if [ -z "${COMPOSE_CMD+x}" ] && [ -f ".env" ]; then
  COMPOSE_CMD=$(grep -E '^[[:space:]]*COMPOSE_CMD=' .env | tail -n 1 | sed -E 's/^[[:space:]]*COMPOSE_CMD=//; s/\r$//; s/^[[:space:]]+|[[:space:]]+$//g; s/^["'\'']|["'\'']$//g; s/^[[:space:]]+|[[:space:]]+$//g')
fi
COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"

# Load COMPOSE_PROFILES from .env if not already set in the environment
if [ -z "${COMPOSE_PROFILES+x}" ] && [ -f ".env" ]; then
  COMPOSE_PROFILES=$(grep -E '^[[:space:]]*COMPOSE_PROFILES=' .env | tail -n 1 | sed -E 's/^[[:space:]]*COMPOSE_PROFILES=//; s/^["'\'']|["'\'']$//g; s/[[:space:]]+//g')
fi

# Resolve services from COMPOSE_PROFILES so older podman-compose versions (< 1.1)
# that ignore Compose profiles behave consistently with Docker Compose.
SERVICES=(mexal-automator)
if [[ ",${COMPOSE_PROFILES:-}," == *",analytic,"* || ",${COMPOSE_PROFILES:-}," == *",*,"* ]]; then
  SERVICES+=(spark-sql metabase)
  echo "Profile 'analytic' enabled (services: ${SERVICES[*]})"
else
  echo "Profile 'analytic' disabled (services: ${SERVICES[*]})"
fi

echo "Building the Docker Compose images..."
$COMPOSE_CMD build "${SERVICES[@]}"

echo "Starting background WebDAV sync to $DOWNLOADS_DIR..."
(
  while true; do
    rclone copy --webdav-url="$WEBDAV_URL" \
      :webdav: "$DOWNLOADS_DIR" 2>/dev/null
    sleep 5
  done
) &
SYNC_PID=$!

# Ensure the background sync loop and containers are stopped on exit
trap 'echo "Stopping WebDAV sync (PID $SYNC_PID) and containers..."; kill "$SYNC_PID" 2>/dev/null; $COMPOSE_CMD down' EXIT INT TERM

echo "Running the services with Docker Compose..."
$COMPOSE_CMD up "${SERVICES[@]}"


