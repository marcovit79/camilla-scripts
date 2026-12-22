FROM gtstef/filebrowser:stable AS filebrowser-stage

FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    nginx \
    libnginx-mod-http-dav-ext \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy FileBrowser Quantum binary, web assets, and musl dynamic loader
COPY --from=filebrowser-stage /lib/ld-musl-*.so.1 /lib/
COPY --from=filebrowser-stage /lib/libc.musl-*.so.1 /lib/
COPY --from=filebrowser-stage /home/filebrowser/filebrowser /app/filebrowser/filebrowser
COPY --from=filebrowser-stage /home/filebrowser/internal /app/filebrowser/internal
COPY --from=filebrowser-stage /home/filebrowser/reduce-rounded-corners.css /app/filebrowser/reduce-rounded-corners.css

WORKDIR /app

# Match mex-puppet and csv-db UID/GID (1000) for shared volume permissions
RUN groupadd -g 1000 appgroup && \
    useradd -u 1000 -g appgroup -m -s /bin/bash appuser && \
    mkdir -p /app/files/downloads /app/files/tmp /app/files/scripts /app/filebrowser/data /app/filebrowser/tmp && \
    chown -R appuser:appgroup /app

USER appuser

COPY docker/front-end/nginx.conf .
COPY docker/front-end/start_nginx.sh .
COPY docker/front-end/filebrowser.yaml ./filebrowser/config.yaml
COPY docker/front-end/index.html .
COPY docker/front-end/assets/ ./assets

EXPOSE 6080

CMD ["/app/start_nginx.sh"]
