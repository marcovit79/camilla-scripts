FROM docker.io/metabase/metabase:latest

USER root

RUN apk add --no-cache python3 && \
    mkdir -p /metabase-data && \
    chmod -R 777 /metabase-data

COPY docker/metabase/init_metabase.py /app/init_metabase.py
COPY docker/metabase/entrypoint.sh /app/entrypoint.sh

RUN chmod +x /app/init_metabase.py /app/entrypoint.sh

ENV MB_DB_FILE=/metabase-data/metabase.db

EXPOSE 3000

ENTRYPOINT ["/app/entrypoint.sh"]
