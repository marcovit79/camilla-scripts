#!/bin/bash

WEBDAV_URL="http://localhost:8080/webdav/"
DOWNLOADS_DIR="$(pwd)/downloads"

mkdir -p "$DOWNLOADS_DIR"

COMPOSE_CMD="podman-compose"

echo "Building the Docker Compose images..."
$COMPOSE_CMD build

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
$COMPOSE_CMD up


