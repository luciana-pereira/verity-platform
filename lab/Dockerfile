# Executor dos testes do laboratório (D-10). Não é a aplicação VERITY: ambiente próprio,
# dependências próprias, só o necessário para falar HTTP com o Juice Shop isolado.
FROM python:3.12-slim
WORKDIR /lab
RUN pip install --no-cache-dir --only-binary :all: pytest==9.2.0 httpx==0.28.1
COPY tests/ ./tests/
COPY findings/ ./findings/
ENTRYPOINT []
