#!/usr/bin/env bash
# Frontend e backend juntos, em modo de desenvolvimento, com um comando.
#
# Uso: bash scripts/dev-stack.sh [--tampered]
#   Atalho para `bash scripts/dev.sh --hot`: prepara o ambiente, gera um registro sintético
#   assinado, aplica as migrações num SQLite temporário e inicia:
#     - o backend FastAPI com recarga automática em http://127.0.0.1:${VERITY_PORT:-8000};
#     - o Vite com recarga automática em http://127.0.0.1:${VERITY_FRONTEND_PORT:-5173},
#       com proxy de /api para o backend.
#   Ctrl+C encerra os dois e apaga os arquivos temporários. Detalhes em
#   docs/operations/local-development.md.
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/dev.sh" --hot "$@"
