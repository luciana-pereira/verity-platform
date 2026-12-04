#!/usr/bin/env bash
# Execução local com um comando.
#
# Uso: bash scripts/dev.sh [--hot] [--tampered]
#   (padrão)     backend FastAPI servindo o build do frontend na mesma origem (como em produção).
#   --hot        desenvolvimento: backend com recarga automática e o servidor Vite do frontend
#                rodando juntos; `scripts/dev-stack.sh` é um atalho para este modo.
#   --tampered   usa um registro adulterado depois de assinado; a verificação responde
#                UNABLE_TO_CONFIRM com SIGNATURE_INVALID (demonstra a falha segura).
# Variáveis opcionais: VERITY_PORT (backend, padrão 8000) e VERITY_FRONTEND_PORT (Vite no modo
# --hot, padrão 5173).
#
# O que o script faz:
#   - carrega o NVM e exige Node 24 e npm;
#   - exige uv e Python 3.12; sincroniza os ambientes do backend e do signer com `uv sync --frozen`
#     e o frontend com `npm ci` quando faltarem;
#   - gera chave e registro SINTÉTICOS num diretório temporário (0700) fora do repositório;
#   - aplica as migrações num banco SQLite temporário e compila o frontend (só no modo padrão);
#   - inicia o backend (e, no modo --hot, o Vite) somente em 127.0.0.1 e confirma o health check;
#   - ao receber Ctrl+C (ou se um dos processos terminar), encerra tudo e apaga o diretório
#     temporário.
# Não usa chaves reais, credenciais pessoais, dados reais nem rede, além da instalação de dependências.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$REPO/apps/backend"
FRONTEND="$REPO/apps/frontend"
SIGNER_DIR="$REPO/signer"
HOST="127.0.0.1" # fixo de propósito: sem exposição fora da máquina local
PORT="${VERITY_PORT:-8000}"
FRONTEND_PORT="${VERITY_FRONTEND_PORT:-5173}"
MODE="valid"
HOT=0
WORK=""
SERVER_PID=""
FRONTEND_PID=""

info() { printf '\n== %s\n' "$1"; }
die() { printf 'ERRO: %s\n' "$1" >&2; exit 1; }

for arg in "$@"; do
  case "$arg" in
    --tampered) MODE="tampered" ;;
    --hot) HOT=1 ;;
    -h | --help) sed -n '2,24p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "argumento desconhecido: $arg (use --help)" ;;
  esac
done
case "$PORT" in
  '' | *[!0-9]*) die "VERITY_PORT deve ser um número" ;;
esac
if [ "$PORT" -lt 1024 ] || [ "$PORT" -gt 65535 ]; then die "VERITY_PORT deve estar entre 1024 e 65535"; fi
case "$FRONTEND_PORT" in
  '' | *[!0-9]*) die "VERITY_FRONTEND_PORT deve ser um número" ;;
esac
if [ "$FRONTEND_PORT" -lt 1024 ] || [ "$FRONTEND_PORT" -gt 65535 ] || [ "$FRONTEND_PORT" = "$PORT" ]; then
  die "VERITY_FRONTEND_PORT deve estar entre 1024 e 65535 e ser diferente de VERITY_PORT"
fi

cleanup() {
  trap - EXIT INT TERM
  if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
    wait "$FRONTEND_PID" 2>/dev/null || true
    printf '\nFrontend (Vite) encerrado.\n'
  fi
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
    printf '\nServidor encerrado.\n'
  fi
  case "$WORK" in
    "${TMPDIR:-/tmp}"/verity-dev.*) rm -rf -- "$WORK" ;; # só remove o diretório criado por este script
  esac
}
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM
trap cleanup EXIT

info "1. Node e npm (NVM carregado explicitamente)"
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
if [ -s "$NVM_DIR/nvm.sh" ]; then
  set +u # o nvm.sh usa variáveis não definidas
  # shellcheck disable=SC1091
  . "$NVM_DIR/nvm.sh"
  nvm use 24 >/dev/null 2>&1 || { set -u; die "Node 24 não instalado no nvm. Execute: nvm install 24"; }
  set -u
fi
command -v node >/dev/null 2>&1 || die "node não encontrado. Instale o nvm e execute: nvm install 24"
command -v npm >/dev/null 2>&1 || die "npm não encontrado"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" = "24" ] || die "Node 24 é obrigatório (encontrado $(node -v)); veja engines em apps/frontend/package.json"
echo "node $(node -v), npm $(npm -v)"

info "2. Python 3.12, uv e dependências"
# O instalador oficial do uv coloca o binário em ~/.local/bin, que nem todo shell tem no PATH.
if ! command -v uv >/dev/null 2>&1 && [ -x "$HOME/.local/bin/uv" ]; then
  PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null 2>&1 || die "uv não encontrado. Instale conforme https://docs.astral.sh/uv/"
ensure_venv() { # $1 diretório do projeto, $2 módulos que precisam importar
  local dir="$1" probe="$2"
  if [ ! -x "$dir/.venv/bin/python" ] || ! "$dir/.venv/bin/python" -c "$probe" 2>/dev/null; then
    echo "sincronizando $(basename "$dir") com 'uv sync --frozen'"
    (cd "$dir" && uv sync --frozen) || die "falha ao sincronizar $dir"
  fi
  "$dir/.venv/bin/python" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' \
    || die "$dir/.venv não usa Python 3.12"
  "$dir/.venv/bin/python" -c "$probe" 2>/dev/null || die "dependências ausentes em $dir/.venv"
}
ensure_venv "$BACKEND" 'import fastapi, uvicorn, alembic, sqlalchemy, pydantic_settings, cryptography, ada_url'
ensure_venv "$SIGNER_DIR" 'import cryptography'
echo "backend e signer prontos ($("$BACKEND/.venv/bin/python" --version))"
if [ ! -d "$FRONTEND/node_modules" ] || [ "$FRONTEND/package-lock.json" -nt "$FRONTEND/node_modules/.package-lock.json" ]; then
  echo "instalando o frontend com 'npm ci'"
  (cd "$FRONTEND" && npm ci --no-audit --no-fund) || die "falha em npm ci"
fi

if (exec 3<>"/dev/tcp/$HOST/$PORT") 2>/dev/null; then
  die "a porta $HOST:$PORT já está em uso; escolha outra com VERITY_PORT"
fi
if [ "$HOT" = "1" ] && (exec 3<>"/dev/tcp/$HOST/$FRONTEND_PORT") 2>/dev/null; then
  die "a porta $HOST:$FRONTEND_PORT já está em uso; escolha outra com VERITY_FRONTEND_PORT"
fi

info "3. Dados e chave sintéticos (diretório temporário fora do repositório)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/verity-dev.XXXXXX")"
SIGNER="$SIGNER_DIR/bin/verity-signer"
PASS="synthetic-dev-passphrase-$(date +%s)-$$" # sintética e descartada ao final
cd "$WORK"
printf '%s\n' "$PASS" | "$SIGNER" keygen --private-key keys/dev-private.pem \
  --public-key keys/dev-public.json --passphrase-stdin >/dev/null
"$SIGNER_DIR/.venv/bin/python" - <<'PY'
import json
from datetime import UTC, datetime, timedelta

now = datetime.now(UTC).replace(microsecond=0)
f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
window = {"not_before": f(now), "expires_at": f(now + timedelta(hours=12))}
public = json.load(open("keys/dev-public.json"))


def entry(entry_id, channel_type, value, label, status="ACTIVE", **extra):
    return {"entry_id": entry_id, "channel_type": channel_type, "normalized_value": value,
            "status": status, **window, "display_label": label, **extra}


payload = {
    "schema_version": "1", "registry_id": "verity-demo", "trust_epoch": 1, "sequence": 1,
    "issued_at": f(now), **window, "key_id": public["key_id"], "previous_document_hash": "",
    "code_prefixes": ["GLN"],
    "entries": [
        entry("e-site", "URL_ORIGIN", "https://glina.example", "Portal de atendimento (sintético)"),
        entry("e-dom", "DOMAIN", "glina.example", "Domínio institucional (sintético)"),
        entry("e-mail", "EMAIL", "atendimento@glina.example", "E-mail de atendimento (sintético)"),
        entry("e-old", "EMAIL", "antigo@glina.example", "E-mail antigo (sintético)", status="REVOKED"),
        entry("e-tel", "PHONE_TEST", "+5511999990000", "Central telefônica de teste (sintética)"),
        entry("c-ok", "INSTITUTION_REFERENCE_CODE", "GLN202611", "Campanha de novembro (sintética)",
              bound_channels=["e-site", "e-mail", "e-old"]),
    ],
}
json.dump(payload, open("registry.json", "w"), ensure_ascii=False)
json.dump({"registry_id": "verity-demo", "trust_epoch": 1, "keys": [{**public, "status": "ACTIVE"}]},
          open("anchors.json", "w"))
PY
printf '%s\n' "$PASS" | "$SIGNER" sign --input registry.json --key keys/dev-private.pem \
  --output signed-registry.json --log keys/signatures.jsonl --passphrase-stdin --yes >/dev/null
REGISTRY_FILE="$WORK/signed-registry.json"
if [ "$MODE" = "tampered" ]; then
  "$SIGNER_DIR/.venv/bin/python" - <<'PY'
import json

envelope = json.load(open("signed-registry.json"))
envelope["payload"]["entries"][0]["normalized_value"] = "https://glina-falso.example"
json.dump(envelope, open("tampered-registry.json", "w"), ensure_ascii=False)
PY
  REGISTRY_FILE="$WORK/tampered-registry.json"
  echo "registro ADULTERADO depois de assinado (--tampered)"
else
  echo "registro sintético assinado pelo Offline Signer"
fi

info "4. Migrações do banco temporário"
DATABASE_URL="sqlite:///$WORK/verity.db"
export PYTHONPATH="$BACKEND/src:$REPO/packages/trust-core/src"
(cd "$BACKEND" && DATABASE_URL="$DATABASE_URL" .venv/bin/alembic upgrade head >"$WORK/alembic.log" 2>&1) \
  || { cat "$WORK/alembic.log" >&2; die "falha nas migrações"; }
echo "alembic upgrade head: ok"

if [ "$HOT" = "1" ]; then
  info "5. Frontend em modo de desenvolvimento (sem build; o Vite serve o código-fonte)"
  echo "o build é dispensado no modo --hot"
else
  info "5. Build do frontend"
  (cd "$FRONTEND" && npm run build >"$WORK/build.log" 2>&1) \
    || { tail -n 30 "$WORK/build.log" >&2; die "falha no build do frontend"; }
  echo "apps/frontend/dist gerado"
fi

if [ "$HOT" = "1" ]; then
  info "6. Backend FastAPI com recarga automática (somente $HOST)"
else
  info "6. Backend FastAPI servindo o frontend (somente $HOST)"
fi
(
  cd "$BACKEND"
  # No modo --hot o frontend vem do Vite; no padrão, do build servido na mesma origem.
  DIST_ENV=()
  RELOAD=()
  if [ "$HOT" = "1" ]; then
    RELOAD=(--reload --reload-dir src --reload-dir ../../packages/trust-core/src)
  else
    DIST_ENV=(FRONTEND_DIST_PATH="$FRONTEND/dist")
  fi
  exec env APP_ENV=local-dev DATABASE_URL="$DATABASE_URL" LOG_LEVEL=WARNING \
    TRUST_ANCHORS_PATH="$WORK/anchors.json" REGISTRY_DOCUMENT_PATH="$REGISTRY_FILE" \
    "${DIST_ENV[@]}" \
    INCIDENT_ADMIN_API_ENABLED=true OUTBOX_DISPATCHER_ENABLED=true OUTBOX_DISPATCH_INTERVAL_SECONDS=2 \
    .venv/bin/uvicorn verity.main:create_app --factory --host "$HOST" --port "$PORT" \
    --log-level warning "${RELOAD[@]}"
) &
SERVER_PID=$!
URL="http://$HOST:$PORT"
READY=0
for _ in $(seq 1 60); do
  kill -0 "$SERVER_PID" 2>/dev/null || die "o servidor encerrou durante a inicialização"
  if curl -fsS --max-time 2 "$URL/api/v1/health" >/dev/null 2>&1; then READY=1; break; fi
  sleep 0.5
done
[ "$READY" = "1" ] || die "health check não respondeu em 30 s"
echo "health check: $(curl -fsS "$URL/api/v1/health")"
UI_URL="$URL"
if [ "$HOT" = "1" ]; then
  info "7. Frontend Vite com recarga automática (somente $HOST, proxy de /api para o backend)"
  (
    cd "$FRONTEND"
    exec env VERITY_API_URL="$URL" node_modules/.bin/vite --host "$HOST" \
      --port "$FRONTEND_PORT" --strictPort --clearScreen false
  ) &
  FRONTEND_PID=$!
  UI_URL="http://$HOST:$FRONTEND_PORT"
  READY=0
  for _ in $(seq 1 60); do
    kill -0 "$FRONTEND_PID" 2>/dev/null || die "o Vite encerrou durante a inicialização"
    if curl -fsS --max-time 2 "$UI_URL/" >/dev/null 2>&1; then READY=1; break; fi
    sleep 0.5
  done
  [ "$READY" = "1" ] || die "o Vite não respondeu em 30 s"
  curl -fsS "$UI_URL/api/v1/health" >/dev/null || die "o proxy /api do Vite não alcançou o backend"
  echo "proxy /api do Vite -> backend: ok"
else
  curl -fsS "$URL/" | grep -q '<div id="root">' || die "o frontend não foi servido em $URL/"
fi

cat <<EOF

VERITY em execução (dados e chave sintéticos, só nesta máquina)
  Interface: $UI_URL/
  API:       $URL/api/v1/health
  Modo:      $( [ "$HOT" = "1" ] && echo "desenvolvimento (recarga automática no backend e no frontend)" || echo "build servido pelo backend (mesma origem, como em produção)" )
  Registro:  $( [ "$MODE" = "tampered" ] && echo "adulterado (esperado: UNABLE_TO_CONFIRM / SIGNATURE_INVALID)" || echo "válido por 12 h" )

Exemplos para a interface (aba Instituição ou Mensagem):
  https://glina.example          -> RECOGNIZED
  antigo@glina.example           -> NOT_RECOGNIZED (canal revogado)
  https://g1ina.example          -> NOT_RECOGNIZED (endereço parecido)
  mensagem sem link ou e-mail    -> UNABLE_TO_CONFIRM (nenhum identificador)
  código de referência           -> GLN202611

Pressione Ctrl+C para encerrar.
EOF
if [ "$HOT" = "1" ]; then
  wait -n "$SERVER_PID" "$FRONTEND_PID" || true # um processo terminou: encerra o outro
else
  wait "$SERVER_PID" || true
fi
