# VERITY: imagem única do backend com o frontend compilado, servidos pela mesma origem (D-FE-2).
# Contexto de build: a raiz do repositório. O .dockerignore deixa entrar só o necessário.
# O Offline Signer, as chaves e os testes NÃO entram na imagem (ADR-0013).

# ---- 1. Frontend: build estático -------------------------------------------------------------
FROM node:24-slim AS frontend
WORKDIR /build/apps/frontend
COPY apps/frontend/package.json apps/frontend/package-lock.json ./
# Sem scripts de instalação de dependências (o único do lock é o fsevents, só do macOS).
RUN npm ci --no-audit --no-fund --ignore-scripts
COPY apps/frontend/ ./
RUN npm run build

# ---- 2. Dependências Python exatamente como no uv.lock (sem as de desenvolvimento) ----------
FROM python:3.12-slim AS python-deps
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
# Só wheels prontos: nenhum pacote é compilado a partir do código-fonte durante o build.
RUN pip install --no-cache-dir --only-binary :all: uv==0.13.9
WORKDIR /app/apps/backend
COPY apps/backend/pyproject.toml apps/backend/uv.lock apps/backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project --no-build

# ---- 3. Execução ------------------------------------------------------------------------------
FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/apps/backend/src:/app/packages/trust-core/src \
    APP_ENV=demo-public \
    LOG_LEVEL=INFO \
    FRONTEND_DIST_PATH=/app/apps/frontend/dist \
    TRUST_ANCHORS_PATH=/app/deploy/registry/anchors.json \
    REGISTRY_DOCUMENT_PATH=/app/deploy/registry/registry.json \
    SECURITY_FINDINGS_PATH=/app/lab/findings
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin verity
WORKDIR /app/apps/backend
COPY --from=python-deps /opt/venv /opt/venv
COPY apps/backend/alembic.ini ./alembic.ini
COPY apps/backend/migrations ./migrations
COPY apps/backend/src ./src
COPY packages/trust-core/src /app/packages/trust-core/src
COPY --from=frontend /build/apps/frontend/dist /app/apps/frontend/dist
COPY deploy /app/deploy
# Security Assurance (D-10): só os documentos de achado (texto público, sem segredo); o
# laboratório propriamente dito (compose, testes contra o Juice Shop) não entra na imagem.
COPY lab/findings /app/lab/findings
RUN chmod 0555 /app/deploy/entrypoint.sh
USER verity
EXPOSE 8000
# O Render usa o healthCheckPath do render.yaml; este serve para executar a imagem fora dele.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health' % os.environ.get('PORT', '8000'), timeout=4)"]
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
