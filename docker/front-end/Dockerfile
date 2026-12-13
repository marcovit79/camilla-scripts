FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    nginx \
    libnginx-mod-http-dav-ext \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Match mex-puppet and csv-db UID/GID (1000) for shared volume permissions
RUN groupadd -g 1000 appgroup && \
    useradd -u 1000 -g appgroup -m -s /bin/bash appuser && \
    mkdir -p /app/downloaded /tmp/mex-puppet && \
    chown -R appuser:appgroup /app /tmp/mex-puppet

USER appuser

COPY docker/front-end/nginx.conf .
COPY docker/front-end/start_nginx.sh .
COPY docker/front-end/index.html .
COPY docker/front-end/control.html .
COPY docker/front-end/assets/ ./assets

EXPOSE 6080

CMD ["/app/start_nginx.sh"]
