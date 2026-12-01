#!/usr/bin/env bash
# Roda os testes do backend contra um PostgreSQL REAL em container descartável (ADR-0018).
#
# Uso: bash scripts/test-postgres.sh [argumentos do pytest]    (padrão: a suíte inteira)
# Variável opcional: VERITY_TEST_POSTGRES_IMAGE (padrão postgres:17-alpine).
#
# O container escuta só em 127.0.0.1, numa porta livre, com senha aleatória sintética, e guarda os
# dados em memória (tmpfs). É parado e removido ao final, inclusive com Ctrl+C. Os testes criam e
# removem bancos próprios nesse servidor; nada existente é tocado.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${VERITY_TEST_POSTGRES_IMAGE:-postgres:17-alpine}"
NAME="verity-test-postgres-$$"

command -v docker >/dev/null 2>&1 || { echo "ERRO: docker não encontrado." >&2; exit 1; }
command -v uv >/dev/null 2>&1 || { echo "ERRO: uv não encontrado (veja o README)." >&2; exit 1; }

PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
PORT="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"

cleanup() {
  trap - EXIT INT TERM
  docker stop "$NAME" >/dev/null 2>&1 || true # --rm remove o container ao parar
}
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM
trap cleanup EXIT

echo "== PostgreSQL de teste ($IMAGE) em 127.0.0.1:$PORT"
docker run -d --rm --name "$NAME" -e POSTGRES_PASSWORD="$PASSWORD" \
  -p "127.0.0.1:$PORT:5432" --tmpfs /var/lib/postgresql/data "$IMAGE" -c fsync=off >/dev/null
for _ in $(seq 1 60); do
  docker exec "$NAME" pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1 && break
  sleep 0.5
done
docker exec "$NAME" pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1 || { echo "ERRO: PostgreSQL não ficou pronto." >&2; exit 1; }

export VERITY_TEST_POSTGRES_URL="postgresql+psycopg://postgres:$PASSWORD@127.0.0.1:$PORT/postgres"
cd "$REPO/apps/backend"
if [[ "$#" -eq 0 ]]; then set -- tests; fi
uv run --frozen pytest "$@"
