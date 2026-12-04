#!/usr/bin/env bash
# Teste de fumaça da imagem de publicação (Dockerfile) contra um PostgreSQL REAL descartável.
#
# Uso: bash scripts/smoke-image.sh [--no-build]
#
# Constrói a imagem, sobe um PostgreSQL e a aplicação em containers numa rede própria, com um
# registro assinado por uma chave EFÊMERA gerada só para o teste (sintética, apagada ao final),
# e confere: migrations, health check, frontend, API, cabeçalhos, rate limit, usuário sem
# privilégio, persistência da marca d'água anti-rollback entre reinícios, recusa de registro
# antigo e comportamento com o banco fora do ar. Escuta só em 127.0.0.1. Nada é publicado.
# Requisitos: docker, curl, python3, e o ambiente do signer (cd signer && uv sync --frozen).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="verity-smoke:local"
SUFFIX="$$"
NET="verity-smoke-net-$SUFFIX"
PG="verity-smoke-pg-$SUFFIX"
APP="verity-smoke-app-$SUFFIX"
BUILD=1
[[ "${1:-}" = "--no-build" ]] && BUILD=0

command -v docker >/dev/null 2>&1 || { echo "ERRO: docker não encontrado." >&2; exit 1; }
[[ -x "$REPO/signer/.venv/bin/python" ]] || { echo "ERRO: execute (cd signer && uv sync --frozen)." >&2; exit 1; }

WORK="$(mktemp -d "${TMPDIR:-/tmp}/verity-smoke.XXXXXX")"
PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
KEYPASS="synthetic-smoke-passphrase-$SUFFIX" # senha da chave efêmera do teste
PORT="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
BASE="http://127.0.0.1:$PORT"
FAILS=0

cleanup() {
  trap - EXIT INT TERM
  docker rm -f "$APP" "$PG" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
  case "$WORK" in "${TMPDIR:-/tmp}"/verity-smoke.*) rm -rf -- "$WORK" ;; esac
}
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM
trap cleanup EXIT

ok() { printf '[OK ] %s\n' "$1"; }
fail() { printf '[FALHA] %s\n' "$1"; FAILS=$((FAILS + 1)); }
check() { # $1 descrição; resto: comando ou função que deve sair com 0
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then ok "$name"; else fail "$name"; fi
}
equals() { [[ "$1" = "$2" ]]; }
contains() { grep -q -- "$2" <<<"$1"; }
http() { curl -s -o "$WORK/body" -D "$WORK/headers" -w '%{http_code}' --max-time 15 "$@" || true; }
jq_py() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print($2)" "$1"; }
header() { grep -i "^$1:" "$WORK/headers" | tr -d '\r' | cut -d: -f2- | sed 's/^ //' || true; }
psql_pg() { docker exec "$PG" psql -U postgres -tA -c "$1"; }
TRIGGER_INVENTORY_SQL="select c.relname || '|' || t.tgname || '|' || p.proname from pg_trigger t join pg_class c on c.oid = t.tgrelid join pg_proc p on p.oid = t.tgfoid where not t.tgisinternal order by (c.relname || '|' || t.tgname || '|' || p.proname) collate \"C\""
EXPECTED_TRIGGERS="ir_incident_events|ir_incident_events_no_delete|shared_reject_modification
ir_incident_events|ir_incident_events_no_truncate|shared_reject_modification
ir_incident_events|ir_incident_events_no_update|shared_reject_modification
ir_incidents|ir_incidents_closed_is_terminal|ir_reject_closed_incident_update
ir_incidents|ir_incidents_related_is_immutable|ir_reject_related_incident_change
ir_incidents|ir_incidents_related_must_be_closed|ir_check_related_incident
shared_audit_checkpoints|shared_audit_checkpoints_no_delete|shared_reject_modification
shared_audit_checkpoints|shared_audit_checkpoints_no_truncate|shared_reject_modification
shared_audit_checkpoints|shared_audit_checkpoints_no_update|shared_reject_modification
shared_audit_log|shared_audit_log_no_delete|shared_reject_modification
shared_audit_log|shared_audit_log_no_truncate|shared_reject_modification
shared_audit_log|shared_audit_log_no_update|shared_reject_modification"
wait_health() {
  for _ in $(seq 1 90); do
    [[ "$(http "$BASE/api/v1/health")" = "200" ]] && return 0
    sleep 1
  done
  return 1
}
start_app() {
  docker rm -f "$APP" >/dev/null 2>&1 || true
  docker run -d --name "$APP" --network "$NET" -p "127.0.0.1:$PORT:8000" \
    -e DATABASE_URL="postgresql://postgres:$PASSWORD@$PG:5432/postgres" \
    -v "$WORK/registry:/app/deploy/registry:ro" "$IMAGE" >/dev/null
}
verify() { # $1 input_type, $2 value; imprime o status HTTP e deixa o corpo em $WORK/body
  http -X POST "$BASE/api/v1/verifications" -H 'Content-Type: application/json' \
    -d "{\"input_type\": \"$1\", \"value\": \"$2\"}"
}
renew() {
  printf '%s\n' "$KEYPASS" | bash "$REPO/scripts/renew-registry.sh" "$@" \
    --deploy-dir "$WORK/registry" --key-dir "$WORK/keys" --passphrase-stdin >/dev/null
  chmod 755 "$WORK/registry"; chmod 644 "$WORK/registry"/*.json
}
absent_from_image() { ! docker exec "$APP" sh -c 'ls /app/signer /app/scripts /app/apps/backend/tests /app/lab 2>/dev/null | grep -q .'; }
# Procura o cabeçalho PEM como linha inteira (existe só em chaves reais); o código que remove
# chaves dos logs menciona a expressão, mas não é uma chave.
no_private_key_in_image() {
  ! docker exec "$APP" sh -c "grep -rIlE '^-----BEGIN [A-Z ]*PRIVATE KEY-----\$' /app 2>/dev/null | grep -q ."
}
not_unhealthy() { [[ "$(docker inspect -f '{{.State.Health.Status}}' "$APP")" != "unhealthy" ]]; }
audit_update_is_refused() {
  local out rc=0
  out="$(docker exec "$PG" psql -U postgres -c "update shared_audit_log set actor = 'x'" 2>&1)" || rc=$?
  [[ "$rc" -ne 0 ]] && contains "$out" "append-only"
}
refuses_to_start() { # $1 DATABASE_URL
  local out rc=0
  out="$(docker run --rm -e DATABASE_URL="$1" "$IMAGE" 2>&1)" || rc=$?
  [[ "$rc" -ne 0 ]] && contains "$out" "PostgreSQL"
}

if [[ "$BUILD" = "1" ]]; then
  echo "== Construindo a imagem ($IMAGE)"
  docker build -q -t "$IMAGE" "$REPO" >/dev/null
fi
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "ERRO: imagem $IMAGE ausente." >&2; exit 1; }

echo "== Registro assinado com chave efêmera (fora do repositório)"
mkdir -p "$WORK/registry" "$WORK/keys"
cp "$REPO/deploy/registry/registry-template.json" "$WORK/registry/"
renew --init
cp "$WORK/registry/registry.json" "$WORK/registry-sequence-1.json"

echo "== PostgreSQL e aplicação"
docker network create "$NET" >/dev/null
docker run -d --name "$PG" --network "$NET" -e POSTGRES_PASSWORD="$PASSWORD" \
  --tmpfs /var/lib/postgresql/data postgres:17-alpine -c fsync=off >/dev/null
for _ in $(seq 1 60); do docker exec "$PG" pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1 && break; sleep 0.5; done
start_app
if wait_health; then ok "health check responde 200 (migrations aplicadas na subida)"; else
  fail "a aplicação não ficou saudável"; docker logs "$APP" 2>&1 | tail -20; exit 1
fi

echo "== Banco e imagem"
check "alembic_version = 0007_incident_related_ref (head)" equals "$(psql_pg 'select version_num from alembic_version')" "0007_incident_related_ref"
# 0001: auditoria e checkpoints (UPDATE, DELETE, TRUNCATE = 6); 0003: ir_incident_events (3);
# 0004: ir_incidents_closed_is_terminal (1); 0007: referência related_incident_id (2). Total 12.
# O conjunto exato (tabela, trigger, função) é conferido, não só a contagem: um trigger trocado,
# ausente ou a mais falha o teste.
check "6 triggers somente inserção da auditoria (shared_*) no PostgreSQL" equals "$(psql_pg "select count(*) from pg_trigger t join pg_class c on c.oid = t.tgrelid where not t.tgisinternal and c.relname in ('shared_audit_log', 'shared_audit_checkpoints')")" "6"
check "3 triggers somente inserção da timeline ir_incident_events" equals "$(psql_pg "select count(*) from pg_trigger t join pg_class c on c.oid = t.tgrelid where not t.tgisinternal and c.relname = 'ir_incident_events'")" "3"
check "trigger de incidente CLOSED terminal em ir_incidents" equals "$(psql_pg "select count(*) from pg_trigger where not tgisinternal and tgname = 'ir_incidents_closed_is_terminal'")" "1"
check "2 triggers da referência related_incident_id em ir_incidents (0007)" equals "$(psql_pg "select count(*) from pg_trigger where not tgisinternal and tgname in ('ir_incidents_related_must_be_closed', 'ir_incidents_related_is_immutable')")" "2"
check "conjunto exato dos 12 triggers (tabela, trigger, função) no PostgreSQL" equals "$(psql_pg "$TRIGGER_INVENTORY_SQL")" "$EXPECTED_TRIGGERS"
check "processo roda sem privilégio (uid 10001)" equals "$(docker exec "$APP" id -u)" "10001"
check "sem signer, scripts, testes nem laboratório na imagem" absent_from_image
check "sem chave privada na imagem" no_private_key_in_image
check "health check do Docker não está 'unhealthy'" not_unhealthy

echo "== API e frontend"
code="$(http "$BASE/")"
if [[ "$code" = "200" ]] && grep -q '<div id="root">' "$WORK/body"; then ok "frontend servido em /"; else fail "frontend servido em /"; fi
check "CSP do frontend presente" test -n "$(header content-security-policy)"
check "GET /api/v1/health" equals "$(http "$BASE/api/v1/health")" "200"
check "CSP da API: default-src 'none'" equals "$(header content-security-policy)" "default-src 'none'; frame-ancestors 'none'"
check "HSTS no ambiente publicado" equals "$(header strict-transport-security)" "max-age=31536000"
check "sem cabeçalho server" test -z "$(header server)"
check "documentação interativa desligada em demo-public" equals "$(http "$BASE/docs")" "404"
check "achados do laboratório fora do produto (404)" equals "$(http "$BASE/api/v1/security-assurance/findings")" "404"
check "registro assinado vigente (200)" equals "$(http "$BASE/api/v1/registry/current")" "200"
check "registro na sequência 1" equals "$(jq_py "$WORK/body" "d['payload']['sequence']")" "1"
verify URL_ORIGIN https://glina.example >/dev/null
check "RECOGNIZED para https://glina.example" equals "$(jq_py "$WORK/body" "d['state']")" "RECOGNIZED"
verify EMAIL antigo@glina.example >/dev/null
check "NOT_RECOGNIZED para canal revogado" equals "$(jq_py "$WORK/body" "d['state']")" "NOT_RECOGNIZED"
http -X POST "$BASE/api/v1/verifications/message" -H 'Content-Type: application/json' -d '{"text": "ola"}' >/dev/null
check "UNABLE_TO_CONFIRM para mensagem sem identificador" equals "$(jq_py "$WORK/body" "d['state']")" "UNABLE_TO_CONFIRM"
python3 -c 'print("x" * 200000)' >"$WORK/big.json" # acima do limite de 128 KiB
check "corpo grande recusado com 413" equals "$(http -X POST "$BASE/api/v1/verifications" -H 'Content-Type: application/json' --data-binary "@$WORK/big.json")" "413"
statuses=""
for _ in $(seq 1 31); do statuses="$statuses $(verify DOMAIN glina.example)"; done
check "rate limit: 429 depois de 30 verificações por minuto" contains "$statuses" "429"
verify DOMAIN glina.example >/dev/null
check "429 traz Retry-After" test -n "$(header retry-after)"

echo "== Persistência da marca d'água entre reinícios (PostgreSQL)"
check "marca d'água gravada no banco (sequência 1)" equals "$(psql_pg 'select sequence from trust_watermarks')" "1"
renew
cp "$WORK/registry/registry.json" "$WORK/registry-sequence-2.json"
start_app
wait_health || fail "reinício com o registro renovado"
check "registro renovado aceito após o reinício (sequência 2)" equals "$(http "$BASE/api/v1/registry/current")$(jq_py "$WORK/body" "d['payload']['sequence']")" "2002"
check "marca d'água avançou para 2" equals "$(psql_pg 'select sequence from trust_watermarks')" "2"
cp "$WORK/registry-sequence-1.json" "$WORK/registry/registry.json"
start_app
wait_health || fail "reinício com o registro antigo"
check "registro antigo recusado depois do reinício (503)" equals "$(http "$BASE/api/v1/registry/current")" "503"
verify URL_ORIGIN https://glina.example >/dev/null
check "rollback: UNABLE_TO_CONFIRM, nunca RECOGNIZED" equals "$(jq_py "$WORK/body" "d['state']")" "UNABLE_TO_CONFIRM"
check "rollback com o motivo ROLLBACK_DETECTED" contains "$(jq_py "$WORK/body" "d['reason_codes']")" "ROLLBACK_DETECTED"
check "rollback registrado na auditoria encadeada" test "$(psql_pg "select count(*) from shared_audit_log where action = 'REGISTRY_DOCUMENT_REJECTED'")" -ge 1
check "UPDATE na auditoria é recusado pelo trigger" audit_update_is_refused

echo "== Banco fora do ar"
cp "$WORK/registry-sequence-2.json" "$WORK/registry/registry.json"
start_app
wait_health || fail "reinício antes do teste sem banco"
docker stop "$PG" >/dev/null
sleep 2
code="$(verify DOMAIN glina.example)"
state="$(jq_py "$WORK/body" "d.get('state', 'sem-estado')" 2>/dev/null || echo 'sem-corpo-json')"
echo "   observado sem o banco, cache frio: HTTP $code, estado $state"
check "cache frio e sem banco: UNABLE_TO_CONFIRM" equals "$state" "UNABLE_TO_CONFIRM"
docker start "$PG" >/dev/null
for _ in $(seq 1 60); do docker exec "$PG" pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1 && break; sleep 0.5; done
start_app
wait_health || fail "reinício para o teste com o cache aquecido"
verify DOMAIN glina.example >/dev/null # aquece o cache do registro com o banco no ar
check "cache aquecido, banco no ar: RECOGNIZED" equals "$(jq_py "$WORK/body" "d['state']")" "RECOGNIZED"
docker stop "$PG" >/dev/null
sleep 2
code="$(verify DOMAIN glina.example)"
state="$(jq_py "$WORK/body" "d.get('state', 'sem-estado')" 2>/dev/null || echo 'sem-corpo-json')"
echo "   observado sem o banco, cache aquecido: HTTP $code, estado $state"
check "sem o banco: resposta controlada, nunca erro 500" test "$code" != "500"
check "sem o banco: nunca confirma por falha (sem 5xx não tratado)" bash -c "case '$code' in 200|503) exit 0;; *) exit 1;; esac"
check "sem o banco o processo segue de pé (health 200)" equals "$(http "$BASE/api/v1/health")" "200"
docker start "$PG" >/dev/null

echo "== Recusas na inicialização"
check "recusa DATABASE_URL vazio" refuses_to_start ""
check "recusa DATABASE_URL SQLite" refuses_to_start "sqlite:///./x.db"

echo
if [[ "$FAILS" -eq 0 ]]; then echo "Teste de fumaça da imagem: TUDO OK"; else echo "Teste de fumaça da imagem: $FAILS falha(s)"; fi
exit "$FAILS"
