#!/bin/sh
set -eu

# Fail fast if required Metabase admin environment variables are missing
python3 -u /app/init_metabase.py --check-env

# Launch background auto-provisioning script once Metabase starts listening
python3 -u /app/init_metabase.py &

# Hand off PID 1 to Metabase's standard entrypoint
exec /app/run_metabase.sh "$@"
