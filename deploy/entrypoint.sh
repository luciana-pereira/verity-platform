#!/bin/sh
# Inicialização da imagem: valida o banco, aplica as migrations e sobe o servidor.
# Qualquer falha encerra o processo com código diferente de zero; o Render então não promove
# o deploy e mantém a versão anterior no ar.
set -eu

PORT="${PORT:-8000}"

# No ambiente publicado o banco é PostgreSQL (ADR-0018). Sem ele, o disco é efêmero e a
# auditoria e a marca d'água anti-rollback se perderiam a cada reinício: não inicia.
case "${DATABASE_URL:-}" in
  postgres://?* | postgresql://?* | postgresql+psycopg://?*) ;;
  *)
    echo "verity: DATABASE_URL (PostgreSQL) is required in the published image" >&2
    exit 1
    ;;
esac

if [ ! -f "${REGISTRY_DOCUMENT_PATH:-}" ] || [ ! -f "${TRUST_ANCHORS_PATH:-}" ]; then
  echo "verity: signed registry or anchors not found; verifications will answer UNABLE_TO_CONFIRM" >&2
fi

echo "verity: applying migrations"
alembic upgrade head

echo "verity: starting on 0.0.0.0:${PORT}"
# Sem log de acesso (traz endereço IP) e sem o cabeçalho "server"; o log estruturado é o da aplicação.
exec uvicorn verity.main:create_app --factory --host 0.0.0.0 --port "${PORT}" \
  --no-access-log --no-server-header
