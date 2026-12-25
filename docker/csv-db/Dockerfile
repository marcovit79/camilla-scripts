FROM python:3.14.8-slim

ENV DEBIAN_FRONTEND=noninteractive

# Install tzdata so ZoneInfo("Europe/Rome") works in slim images
RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Create non-root user matching mex-puppet (UID/GID 1000) for shared volume permissions
RUN groupadd -g 1000 appgroup && \
    useradd -u 1000 -g appgroup -m -s /bin/bash appuser && \
    mkdir -p /app/files/downloads /app/files/duckdb /app/src /app/sql && \
    chown -R appuser:appgroup /app

USER appuser

COPY csv-db/requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Pre-install DuckDB UI extension so container startup does not require downloading it
RUN python3 -c "import duckdb; con = duckdb.connect(':memory:'); con.execute('INSTALL ui; LOAD ui;'); con.close()"

# Pre-install Dash (gropaul/dash) community extension so container startup does not require downloading it
RUN python3 -c "import duckdb; con = duckdb.connect(':memory:'); con.execute('INSTALL dash FROM community;'); con.execute('LOAD dash;'); con.close()"

COPY csv-db/src/ ./src
COPY csv-db/sql/ ./sql

ENV DOWNLOAD_DIR=/app/files/downloads
ENV SQL_SCRIPT_DIR=/app/sql
ENV DATABASE_PATH=/app/files/duckdb/csv_db.duckdb
ENV REFRESH_INTERVAL_SEC=30
ENV RECREATE_TABLES=false
ENV DUCKDB_UI_ENABLED=true
ENV DUCKDB_UI_INTERNAL_PORT=4213
ENV DUCKDB_UI_PROXY_PORT=4214
ENV DASH_ENABLED=true
ENV DASH_HOST=0.0.0.0
ENV DASH_PORT=4200
ENV DASH_ENABLE_CORS=false

EXPOSE 4200 4214

CMD ["python3", "-u", "/app/src/main.py"]
