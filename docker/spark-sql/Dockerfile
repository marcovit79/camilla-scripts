FROM docker.io/apache/spark:3.5.3

USER root

ENV DEBIAN_FRONTEND=noninteractive
ENV SPARK_NO_DAEMONIZE=true

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    supervisor \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/spark/scripts

COPY docker/spark-sql/requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt || \
    pip3 install --no-cache-dir -r requirements.txt

COPY mex-puppet/init-spark/src/ ./src
COPY mex-puppet/init-spark/sql/ ./sql
COPY docker/spark-sql/supervisord.conf .
RUN chmod +x /opt/spark/scripts/src/main.py && \
    mkdir -p /tmp/spark-warehouse /app/downloaded && \
    chmod -R 777 /tmp/spark-warehouse

WORKDIR /opt/spark

EXPOSE 10000 4040

ENTRYPOINT []
CMD ["supervisord", "-c", "/opt/spark/scripts/supervisord.conf"]
