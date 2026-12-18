FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies: ffmpeg, curl, git, ca-certificates, and Node.js 22 LTS (for yt-dlp EJS & bgutil POT server)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    git \
    ca-certificates \
    gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Build bgutil PO-Token HTTP server (helps yt-dlp pass YouTube cloud IP bot checks)
RUN git clone --depth 1 --branch 2.0.2 https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil \
    && cd /opt/bgutil/server \
    && npm ci \
    && npx tsc \
    && rm -rf /opt/bgutil/.git

WORKDIR /app

# Build React frontend into /app/frontend/dist
COPY frontend/package*.json /app/frontend/
RUN cd /app/frontend && npm ci
COPY frontend /app/frontend/
RUN cd /app/frontend && npm run build && rm -rf /app/frontend/node_modules

# Install Python backend dependencies (including bgutil-ytdlp-pot-provider plugin)
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend/

WORKDIR /app/backend
EXPOSE 10000

CMD ["sh", "-c", "node /opt/bgutil/server/build/main.js --host 127.0.0.1 --port 4416 >/tmp/bgutil.log 2>&1 & exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips=*"]
