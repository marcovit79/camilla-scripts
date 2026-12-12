FROM python:3.14.8-slim

# Prevent interactive prompts during apt installations
ENV DEBIAN_FRONTEND=noninteractive


# 1. Install system GUI, VNC, noVNC, Firefox, and Supervisor
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    curl \
    jq \
    xvfb \
    fluxbox \
    x11vnc \
    novnc \
    websockify \
    supervisor \
    firefox-esr \
    xterm \
    tesseract-ocr \
    tesseract-ocr-ita \
    nginx \
    libnginx-mod-http-dav-ext \
    && rm -rf /var/lib/apt/lists/*

# 2. Automatically download and install the latest Geckodriver
RUN GECKODRIVER_VERSION=$(curl -s https://api.github.com/repos/mozilla/geckodriver/releases/latest | jq -r .tag_name) && \
    wget -q "https://github.com/mozilla/geckodriver/releases/download/$GECKODRIVER_VERSION/geckodriver-$GECKODRIVER_VERSION-linux64.tar.gz" -O /tmp/geckodriver.tar.gz && \
    tar -xzf /tmp/geckodriver.tar.gz -C /usr/local/bin/ && \
    rm /tmp/geckodriver.tar.gz && \
    chmod +x /usr/local/bin/geckodriver


WORKDIR /app

# 3. Create a non-root user (UID 1000) and set up the application directory
RUN groupadd -g 1000 appgroup && \
    useradd -u 1000 -g appgroup -m -s /bin/bash appuser
RUN mkdir -p /app/downloaded /tmp/mex-puppet && \
    ln -s /tmp/mex-puppet /app/downloaded/tmp && \
    chown -R appuser:appgroup /app /tmp/mex-puppet
RUN mkdir -p /home/appuser/.fluxbox && \
    echo "[begin] (Fluxbox Menu)\n\
  [exec] (Firefox Browser) {firefox}\n\
  [exec] (Terminal) {xterm}\n\
  [restart] (Restart Menu)\n\
[end]" > /home/appuser/.fluxbox/menu && \
    chown -R appuser:appgroup /home/appuser/.fluxbox
USER appuser

# 4. Copy and install Python requirements
COPY mex-puppet/automator/requirements.txt .
RUN pip install --upgrade pip==26.2.2
RUN pip install --no-cache-dir -r requirements.txt

COPY docker/mexal-automator/supervisord.conf .
COPY docker/mexal-automator/nginx.conf .
COPY docker/mexal-automator/index.html .
COPY mex-puppet/automator/src/ ./src
COPY mex-puppet/automator/sql/ ./sql

ENV DOWNLOAD_DIR=/app/downloaded
ENV SQL_SCRIPT_DIR=/app/sql

EXPOSE 6080

# 9. Run the automator script
CMD ["supervisord", "-c", "/app/supervisord.conf"]
