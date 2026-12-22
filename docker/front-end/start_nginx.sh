#!/bin/sh
set -eu

NS=$(awk '/^nameserver[[:space:]]+/ {print $2; exit}' /etc/resolv.conf || true)
case "$NS" in
  *:*) NS="[$NS]" ;;
esac

mkdir -p /app/files/downloads /app/files/tmp /app/files/scripts /app/filebrowser/data /app/filebrowser/tmp
echo "resolver ${NS:-127.0.0.11} valid=10s ipv6=off;" > /tmp/nginx_resolver.conf

(cd /app/filebrowser && exec /app/filebrowser/filebrowser -c /app/filebrowser/config.yaml >/tmp/filebrowser.log 2>&1) &
FB_PID=$!

/usr/sbin/nginx -c /app/nginx.conf &
NGINX_PID=$!

trap 'kill -TERM "$NGINX_PID" "$FB_PID" 2>/dev/null || true; wait "$NGINX_PID" "$FB_PID" 2>/dev/null || true; exit 0' TERM INT

wait "$NGINX_PID"
STATUS=$?
kill -TERM "$FB_PID" 2>/dev/null || true
wait "$FB_PID" 2>/dev/null || true
exit "$STATUS"
