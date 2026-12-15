#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

export BIND_HOST="127.0.0.1"
WEBDAV_URL="http://127.0.0.1:8080/webdav/"
DOWNLOADS_DIR="${SCRIPT_DIR}/downloads"
SYNC_TAG="camilla-webdav-sync:${SCRIPT_DIR}"
SYNC_HASH=$(printf '%s' "$SCRIPT_DIR" | cksum | awk '{print $1}')
SYNC_PID_FILE="${TMPDIR:-/tmp}/camilla-webdav-sync-${SYNC_HASH}.pid"

DETACH=false
STOP=false

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Options:
  -d, --detach    Build and start containers (and WebDAV sync if enabled) in the background
      --stop      Stop running containers (if present) and any background WebDAV sync
  -h, --help      Show this help message
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    -d|--detach)
      DETACH=true
      shift
      ;;
    --stop)
      STOP=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: Unknown option '$1'." >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [ "$DETACH" = true ] && [ "$STOP" = true ]; then
  echo "Error: --detach and --stop cannot be used together." >&2
  usage >&2
  exit 1
fi

# Load COMPOSE_CMD from .env if not already set in the environment
if [ -z "${COMPOSE_CMD+x}" ] && [ -f ".env" ]; then
  COMPOSE_CMD=$(grep -E '^[[:space:]]*COMPOSE_CMD=' .env | tail -n 1 | sed -E 's/^[[:space:]]*COMPOSE_CMD=//; s/\r$//; s/^[[:space:]]+|[[:space:]]+$//g; s/^["'\'']|["'\'']$//g; s/^[[:space:]]+|[[:space:]]+$//g')
fi
COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"
read -r -a COMPOSE_ARGS <<< "$COMPOSE_CMD"

# Load COMPOSE_PROFILES from .env if not already set in the environment
if [ -z "${COMPOSE_PROFILES+x}" ] && [ -f ".env" ]; then
  COMPOSE_PROFILES=$(grep -E '^[[:space:]]*COMPOSE_PROFILES=' .env | tail -n 1 | sed -E 's/^[[:space:]]*COMPOSE_PROFILES=//; s/^["'\'']|["'\'']$//g; s/[[:space:]]+//g')
fi

# Load WEBDAV_SYNC from .env if not already set in the environment
if [ -z "${WEBDAV_SYNC+x}" ] && [ -f ".env" ]; then
  WEBDAV_SYNC=$(grep -E '^[[:space:]]*WEBDAV_SYNC=' .env | tail -n 1 | sed -E 's/^[[:space:]]*WEBDAV_SYNC=//; s/\r$//; s/^[[:space:]]+|[[:space:]]+$//g; s/^["'\'']|["'\'']$//g; s/^[[:space:]]+|[[:space:]]+$//g')
fi
WEBDAV_SYNC="${WEBDAV_SYNC:-false}"

is_pid_alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || return 1
  local stat
  stat=$(ps -p "$pid" -o stat= 2>/dev/null | tr -d '[:space:]')
  [ -n "$stat" ] && [[ "$stat" != Z* ]]
}

is_sync_pid_running() {
  local pid="$1"
  is_pid_alive "$pid" || return 1
  local comm args
  comm=$(ps -p "$pid" -o comm= 2>/dev/null | tr -d '[:space:]')
  [ "$comm" = "bash" ] || return 1
  args=$(ps -ww -p "$pid" -o args= 2>/dev/null)
  [[ "$args" == *"$SYNC_TAG"* ]]
}

terminate_sync_pid() {
  local pid="$1"
  local pgid
  pgid=$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d '[:space:]')

  # If the sync loop is its own process group leader (started via setsid),
  # signal the whole process group so rclone/sleep children stop immediately.
  if [ -n "$pgid" ] && [ "$pgid" = "$pid" ]; then
    kill -TERM -- -"$pid" 2>/dev/null || true
  else
    kill -TERM "$pid" 2>/dev/null || true
  fi

  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if ! is_pid_alive "$pid"; then
      return 0
    fi
    sleep 0.2
  done

  if [ -n "$pgid" ] && [ "$pgid" = "$pid" ]; then
    kill -KILL -- -"$pid" 2>/dev/null || true
  else
    kill -KILL "$pid" 2>/dev/null || true
  fi
}

stop_webdav_sync() {
  local quiet="${1:-false}"
  local stopped_any=false
  local pid=""

  if [ -f "$SYNC_PID_FILE" ]; then
    pid=$(tr -d '[:space:]' < "$SYNC_PID_FILE" 2>/dev/null)
    if is_sync_pid_running "$pid"; then
      echo "Stopping background WebDAV sync (PID $pid)..."
      terminate_sync_pid "$pid"
      stopped_any=true
    fi
    rm -f "$SYNC_PID_FILE"
  fi

  # Fallback: stop any orphaned sync loop for this workspace if PID file was missing
  local extra_pid
  while IFS= read -r extra_pid; do
    [ -z "$extra_pid" ] && continue
    [ "$extra_pid" = "$$" ] && continue
    if is_sync_pid_running "$extra_pid"; then
      echo "Stopping background WebDAV sync (PID $extra_pid)..."
      terminate_sync_pid "$extra_pid"
      stopped_any=true
    fi
  done < <(ps -ww -eo pid=,comm=,args= 2>/dev/null | awk -v tag="$SYNC_TAG" '$2 == "bash" && index($0, tag) > 0 { print $1 }')

  if [ "$stopped_any" = false ] && [ "$quiet" != "true" ]; then
    echo "No background WebDAV sync process running."
  fi
}

start_webdav_sync() {
  # Stop any previously running sync loop to avoid duplicates
  stop_webdav_sync true

  mkdir -p "$DOWNLOADS_DIR"
  echo "Starting background WebDAV sync to $DOWNLOADS_DIR..."

  local sync_script='
    echo "$$" > "$3"
    child_pid=""
    cleanup_sync() {
      if [ -n "$child_pid" ]; then
        kill "$child_pid" 2>/dev/null || true
      fi
      exit 0
    }
    trap cleanup_sync TERM INT
    while true; do
      rclone copy --webdav-url="$1" :webdav: "$2" >/dev/null 2>&1 &
      child_pid=$!
      wait "$child_pid" 2>/dev/null || true
      sleep 5 &
      child_pid=$!
      wait "$child_pid" 2>/dev/null || true
    done
  '

  rm -f "$SYNC_PID_FILE"
  if command -v setsid >/dev/null 2>&1; then
    setsid bash -c "$sync_script" "$SYNC_TAG" "$WEBDAV_URL" "$DOWNLOADS_DIR" "$SYNC_PID_FILE" </dev/null >/dev/null 2>&1 &
  else
    nohup bash -c "$sync_script" "$SYNC_TAG" "$WEBDAV_URL" "$DOWNLOADS_DIR" "$SYNC_PID_FILE" </dev/null >/dev/null 2>&1 &
  fi

  local bg_pid=$!
  disown "$bg_pid" 2>/dev/null || true

  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if [ -s "$SYNC_PID_FILE" ]; then
      break
    fi
    sleep 0.05
  done

  if [ -s "$SYNC_PID_FILE" ]; then
    SYNC_PID=$(tr -d '[:space:]' < "$SYNC_PID_FILE")
  else
    SYNC_PID="$bg_pid"
    echo "$SYNC_PID" > "$SYNC_PID_FILE"
  fi
  echo "Background WebDAV sync started (PID $SYNC_PID)."
}

stop_containers() {
  local running_ids=""
  local all_ids=""

  if running_ids=$(COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" ps -q 2>/dev/null); then
    if [ -n "$running_ids" ]; then
      echo "Stopping running containers..."
      COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" down
      return $?
    fi

    if all_ids=$(COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" ps -a -q 2>/dev/null) && [ -n "$all_ids" ]; then
      echo "Cleaning up stopped containers..."
      COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" down
      return $?
    fi

    echo "No running containers found."
    return 0
  fi

  # Fallback for older compose tools (e.g. podman-compose) that may not support 'ps -q'
  echo "Stopping containers..."
  COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" down
}

if [ "$STOP" = true ]; then
  stop_webdav_sync
  stop_containers
  exit $?
fi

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
"${COMPOSE_ARGS[@]}" build "${SERVICES[@]}" || exit $?

SYNC_PID=""
if [ "$DETACH" = true ]; then
  echo "Starting the services in detached mode..."
  "${COMPOSE_ARGS[@]}" up -d "${SERVICES[@]}" || exit $?

  if [[ "${WEBDAV_SYNC,,}" == "true" ]]; then
    start_webdav_sync
  else
    stop_webdav_sync true
    echo "WebDAV sync disabled (set WEBDAV_SYNC=true in .env to enable rclone sync)"
  fi

  echo "Services are running in the background. Run './$(basename "$0") --stop' to stop them."
  exit 0
fi

if [[ "${WEBDAV_SYNC,,}" == "true" ]]; then
  start_webdav_sync
else
  stop_webdav_sync true
  echo "WebDAV sync disabled (set WEBDAV_SYNC=true in .env to enable rclone sync)"
fi

cleanup() {
  trap - EXIT INT TERM
  stop_webdav_sync true
  stop_containers
}

# Ensure the background sync loop (if active) and containers are stopped on exit
trap cleanup EXIT INT TERM

echo "Running the services with Docker Compose..."
"${COMPOSE_ARGS[@]}" up "${SERVICES[@]}"


