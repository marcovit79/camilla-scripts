#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

export BIND_HOST="127.0.0.1"

DETACH=false
STOP=false

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Options:
  -d, --detach    Build and start containers in the background
      --stop      Stop running containers (if present)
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

# Load DEVELOP from .env if not already set in the environment
if [ -z "${DEVELOP+x}" ] && [ -f ".env" ]; then
  DEVELOP=$(grep -E '^[[:space:]]*DEVELOP=' .env | tail -n 1 | sed -E 's/^[[:space:]]*DEVELOP=//; s/\r$//; s/^[[:space:]]+|[[:space:]]+$//g; s/^["'\'']|["'\'']$//g; s/^[[:space:]]+|[[:space:]]+$//g')
fi

COMPOSE_FILE_ARGS=(-f docker-compose.yml)
DEVELOP_ENABLED=false
case "${DEVELOP,,}" in
  1|true|yes|on)
    DEVELOP_ENABLED=true
    COMPOSE_FILE_ARGS+=(-f docker-compose.develop.yml)
    ;;
esac

stop_containers() {
  local running_ids=""
  local all_ids=""

  if running_ids=$(COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" ps -q 2>/dev/null); then
    if [ -n "$running_ids" ]; then
      echo "Stopping running containers..."
      COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" down
      return $?
    fi

    if all_ids=$(COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" ps -a -q 2>/dev/null) && [ -n "$all_ids" ]; then
      echo "Cleaning up stopped containers..."
      COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" down
      return $?
    fi

    echo "No running containers found."
    return 0
  fi

  # Fallback for older compose tools (e.g. podman-compose) that may not support 'ps -q'
  echo "Stopping containers..."
  COMPOSE_PROFILES="*" "${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" down
}

if [ "$STOP" = true ]; then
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

if [ "$DEVELOP_ENABLED" = true ]; then
  echo "DEVELOP mode enabled (using docker-compose.develop.yml bind mounts)"
else
  echo "DEVELOP mode disabled (using baked-in image src/sql)"
fi

echo "Building the Docker Compose images..."
"${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" build "${SERVICES[@]}" || exit $?

if [ "$DETACH" = true ]; then
  echo "Starting the services in detached mode..."
  "${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" up -d "${SERVICES[@]}" || exit $?

  echo "Services are running in the background. Run './$(basename "$0") --stop' to stop them."
  exit 0
fi

cleanup() {
  trap - EXIT INT TERM
  stop_containers
}

# Ensure containers are stopped on exit
trap cleanup EXIT INT TERM

echo "Running the services with Docker Compose..."
"${COMPOSE_ARGS[@]}" "${COMPOSE_FILE_ARGS[@]}" up "${SERVICES[@]}"
