# VERITY: simulador EVM isolado (ADR-0024). Contexto de build: apps/evm-simulator.
# Uma única porta pública (a da API, padrão 7860). O Anvil escuta só em 127.0.0.1:8545 dentro do
# container e nunca é publicado. Nenhuma chave, segredo ou RPC externo entra na imagem.
# Só dentro do container a API escuta no endereço não especificado (SIMULATOR_BIND_HOST), para
# receber o tráfego da porta publicada; fora dele o padrão é o loopback. A exposição real é
# decidida pela publicação da porta (`-p 127.0.0.1:7860:7860` no uso local).

# ---- 1. Contrato: compilado a partir do código-fonte, com solc fixado por digest -------------
# O solc (GPL-3.0) é só ferramenta de build: fica neste estágio e não vai para a imagem final.
FROM ethereum/solc@sha256:b3b83d65e1eae916b58e0c19b9051afa7ffc93e00f8210196639dee794a2a98a AS solc
COPY contracts/DemoToken.sol /src/DemoToken.sol
COPY contracts/DivergentToken.sol /src/DivergentToken.sol
# DivergentToken: fixture sintética divergente de teste (D-TX-5), só para R-TX-018 e R-TX-019.
RUN ["/usr/bin/solc", "--optimize", "--optimize-runs", "200", "--evm-version", "cancun", \
     "--bin", "-o", "/out", "/src/DemoToken.sol", "/src/DivergentToken.sol"]

# ---- 2. Anvil (Foundry 1.5.1, MIT OR Apache-2.0), fixado por digest -------------------------
FROM ghcr.io/foundry-rs/foundry@sha256:043752653d5be351c71709091b3db97c4421c907eb40ea294195e7f532aadf46 AS foundry

# ---- 3. Dependências Python exatamente como no uv.lock ---------------------------------------
FROM python:3.12-slim AS python-deps
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
RUN pip install --no-cache-dir --only-binary :all: uv==0.13.9
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-build

# ---- 4. Execução -----------------------------------------------------------------------------
FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/src SIMULATOR_ANVIL_BIN=/usr/local/bin/anvil \
    SIMULATOR_CONTRACT_BIN=/app/contracts/DemoToken.bin \
    SIMULATOR_DIVERGENT_CONTRACT_BIN=/app/contracts/DivergentToken.bin PORT=7860 \
    SIMULATOR_IN_CONTAINER=true SIMULATOR_BIND_HOST=0.0.0.0
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin simulator
WORKDIR /app
COPY --from=python-deps /opt/venv /opt/venv
COPY --from=foundry /usr/local/bin/anvil /usr/local/bin/anvil
COPY --from=solc /out/DemoToken.bin /app/contracts/DemoToken.bin
COPY --from=solc /out/DivergentToken.bin /app/contracts/DivergentToken.bin
COPY src ./src
USER simulator
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '7860'), timeout=4)"]
CMD ["python", "-m", "verity_evm_simulator"]

# ---- 5. Testes (CI e verificação local): Anvil real + pytest ---------------------------------
FROM runtime AS test
USER root
COPY --from=python-deps /usr/local/bin/uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --frozen --no-install-project --no-build
COPY tests ./tests
USER simulator
CMD ["python", "-m", "pytest", "-p", "no:cacheprovider", "-v"]

# ---- 6. Imagem padrão: igual a `runtime` -----------------------------------------------------
# O último estágio é o que um build sem `--target` produz. O Render não tem campo de target
# (Dockerfile Path, Docker Context e Docker Command apenas): sem este estágio, ele construiria
# `test` e rodaria o pytest. O BuildKit não constrói `test` para chegar aqui.
FROM runtime AS release
