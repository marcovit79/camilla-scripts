#!/bin/sh
set -eu

NS=$(awk '/^nameserver[[:space:]]+/ {print $2; exit}' /etc/resolv.conf || true)
case "$NS" in
  *:*) NS="[$NS]" ;;
esac

echo "resolver ${NS:-127.0.0.11} valid=10s ipv6=off;" > /tmp/nginx_resolver.conf
exec /usr/sbin/nginx -c /app/nginx.conf
