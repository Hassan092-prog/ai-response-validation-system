# ---- Stage 1: build the React frontend ----
FROM node:22-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: build Python deps (compilers live only here) ----
FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt requirements-kb.txt ./
RUN pip install --upgrade pip \
    && pip install -r requirements.txt -r requirements-kb.txt \
    && pip install --upgrade "setuptools>=84.1.0"
# Bake the ONNX embedding model (SHA-256 checked by Chroma) so the runtime never downloads it
RUN python -c "from pathlib import Path; from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2 as M; M.DOWNLOAD_PATH = Path('/opt/models/all-MiniLM-L6-v2'); M()(['warm-up'])" \
    && rm -f /opt/models/all-MiniLM-L6-v2/onnx.tar.gz

# ---- Stage 3: runtime ----
FROM python:3.12-slim
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid 1000 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/models /opt/models
COPY backend/ ./backend/
COPY scripts/ ./scripts/
COPY --from=frontend /build/frontend/dist ./frontend/dist
RUN mkdir -p /app/data && chown app:app /app/data

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    HF_HUB_OFFLINE=1 \
    ARVS_EMBEDDING_MODEL_DIR=/opt/models/all-MiniLM-L6-v2 \
    ANONYMIZED_TELEMETRY=False \
    ARVS_DATA_DIR=/app/data \
    ARVS_WEIGHTS_FILE=/app/data/weights.json \
    ARVS_LOG_FILE="" \
    FORWARDED_ALLOW_IPS=127.0.0.1

USER app
EXPOSE 8005
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT','8005'), timeout=4).status == 200 else 1)"]
CMD ["sh", "-c", "exec uvicorn backend.api.main:app --host 0.0.0.0 --port ${PORT:-8005} --proxy-headers"]
