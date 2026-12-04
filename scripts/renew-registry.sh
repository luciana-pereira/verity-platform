#!/usr/bin/env bash
# Gera ou renova o registro assinado da demonstração pública (P-TR-01, ADR-0013).
#
# Roda na ESTAÇÃO DO CUSTODIANTE, nunca no servidor. Usa o Offline Signer: a chave privada
# fica cifrada fora do repositório e este script nunca a lê nem a imprime.
#
# Uso:
#   bash scripts/renew-registry.sh --init       # primeira vez: gera a chave e o registro 1
#   bash scripts/renew-registry.sh              # renova: nova sequência, validade a partir de agora
#   bash scripts/renew-registry.sh --status     # mostra sequência e quanto falta para expirar
# Opções:
#   --hours N         validade em horas, de 1 a 24 (padrão 24)
#   --key-dir DIR     onde ficam a chave privada e a pública (padrão ~/.verity-signer, fora do Git)
#   --deploy-dir DIR  onde estão registry-template.json, anchors.json e registry.json
#                     (padrão deploy/registry)
#   --passphrase-stdin  lê a senha da primeira linha da entrada padrão (só para testes)
#   --unattended --passphrase-file ARQ
#                     renovação operacional automática (ADR-0013, emenda de 2026-12-04): perfil
#                     REGISTRY_RENEWAL do signer, a partir do registry.json atual. Só muda a
#                     vigência e a sequência; entradas e chave ficam iguais. ARQ é um arquivo
#                     0600 do host isolado, fora do repositório. Não gera chave, não publica e
#                     não faz commit: grava o registry.json conferido.
#
# O registro vale no máximo 24 h. Renove pouco antes da apresentação e, depois, a cada 24 h.
# Depois de renovar: commit e push de deploy/registry/registry.json. O push dispara o deploy.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SIGNER="$REPO/signer/bin/verity-signer"
SIGNER_PY="$REPO/signer/.venv/bin/python"
KEY_DIR="${HOME}/.verity-signer"
DEPLOY_DIR="$REPO/deploy/registry"
HOURS=24
MODE="renew"
STDIN_PASS=0
UNATTENDED=0
PASS_FILE=""
WORK=""

die() { printf 'ERRO: %s\n' "$1" >&2; exit 1; }
info() { printf '%s\n' "$1"; }

while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --init) MODE="init" ;;
    --status) MODE="status" ;;
    --hours) [[ "$#" -ge 2 ]] || die "--hours exige um valor"; HOURS="$2"; shift ;;
    --key-dir) [[ "$#" -ge 2 ]] || die "--key-dir exige um valor"; KEY_DIR="$2"; shift ;;
    --deploy-dir) [[ "$#" -ge 2 ]] || die "--deploy-dir exige um valor"; DEPLOY_DIR="$2"; shift ;;
    --passphrase-stdin) STDIN_PASS=1 ;;
    --unattended) UNATTENDED=1 ;;
    --passphrase-file) [[ "$#" -ge 2 ]] || die "--passphrase-file exige um valor"; PASS_FILE="$2"; shift ;;
    -h | --help) sed -n '2,31p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "argumento desconhecido: $1 (use --help)" ;;
  esac
  shift
done
case "$HOURS" in '' | *[!0-9]*) die "--hours deve ser um inteiro" ;; esac
if [[ "$HOURS" -lt 1 ]] || [[ "$HOURS" -gt 24 ]]; then die "--hours deve estar entre 1 e 24 (P-TR-01)"; fi

[[ -x "$SIGNER_PY" ]] || die "ambiente do signer ausente. Execute: (cd signer && uv sync --frozen)"
if [[ "$UNATTENDED" = "1" ]]; then
  [[ -n "$PASS_FILE" ]] || die "--unattended exige --passphrase-file"
  [[ "$MODE" = "renew" ]] || die "--unattended só renova; --init e cerimônias são interativas"
  [[ "$STDIN_PASS" = "0" ]] || die "--unattended não usa --passphrase-stdin"
  PASS_REAL="$(realpath -m "$PASS_FILE")"
  case "$PASS_REAL/" in "$REPO"/*) die "--passphrase-file não pode ficar dentro do repositório" ;; esac
elif [[ -n "$PASS_FILE" ]]; then
  die "--passphrase-file só existe com --unattended"
fi
TEMPLATE="$DEPLOY_DIR/registry-template.json"
ANCHORS="$DEPLOY_DIR/anchors.json"
CURRENT="$DEPLOY_DIR/registry.json"
PRIVATE="$KEY_DIR/registry-private.pem"
PUBLIC="$KEY_DIR/registry-public.json"
export PYTHONPATH="$REPO/signer/src:$REPO/packages/trust-core/src"

py() { "$SIGNER_PY" "$@"; }

if [[ "$MODE" = "status" ]]; then
  [[ -f "$CURRENT" ]] || die "ainda não há $CURRENT. Execute com --init"
  py - "$CURRENT" <<'PY'
import json, sys
from datetime import UTC, datetime
payload = json.load(open(sys.argv[1]))["payload"]
end = datetime.strptime(payload["expires_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
left = (end - datetime.now(UTC)).total_seconds() / 3600
print(f"registro {payload['registry_id']}  sequência {payload['sequence']}  key_id {payload['key_id']}")
print(f"vigência {payload['not_before']} até {payload['expires_at']}")
print(f"situação: {'VÁLIDO, faltam %.1f h' % left if left > 0 else 'EXPIRADO há %.1f h; renove' % -left}")
sys.exit(0 if left > 0 else 2)
PY
  exit $?
fi

# A chave privada nunca pode ficar dentro do repositório (checado antes de criar qualquer pasta).
KEY_REAL="$(realpath -m "$KEY_DIR")"
case "$KEY_REAL/" in "$REPO"/*) die "--key-dir não pode ficar dentro do repositório ($KEY_REAL)" ;; esac
mkdir -p "$KEY_DIR"
chmod 700 "$KEY_DIR"
if [[ "$UNATTENDED" = "1" ]]; then
  [[ -f "$PRIVATE" ]] || die "chave não encontrada em $KEY_DIR; a operação automática nunca gera chave"
  if [[ ! -f "$CURRENT" ]] || [[ ! -f "$ANCHORS" ]]; then die "renovação automática exige $CURRENT e $ANCHORS"; fi
  WORK="$(mktemp -d "${TMPDIR:-/tmp}/verity-registry.XXXXXX")"
  trap 'rm -rf -- "$WORK"' EXIT
  info "== Renovação operacional automática (perfil REGISTRY_RENEWAL, $HOURS h)"
  "$SIGNER" renew --current "$CURRENT" --anchors "$ANCHORS" --key "$PRIVATE" \
    --output "$WORK/registry.json" --hours "$HOURS" --log "$KEY_DIR/signatures.jsonl" \
    --unattended --passphrase-file "$PASS_FILE" || die "renovação recusada; nada foi alterado"
  "$SIGNER" verify --input "$WORK/registry.json" --public-key "$PUBLIC" >/dev/null \
    || die "a assinatura renovada não confere com a chave pública; nada foi alterado"
  cp "$WORK/registry.json" "$CURRENT.new"
  mv -f "$CURRENT.new" "$CURRENT"
  SEQ="$(py -c 'import json,sys; print(json.load(open(sys.argv[1]))["payload"]["sequence"])' "$CURRENT")"
  info "Registro renovado em $CURRENT (sequência $SEQ). A publicação (commit e deploy) é outra etapa."
  exit 0
fi
[[ -f "$TEMPLATE" ]] || die "modelo ausente: $TEMPLATE"

PASS=""
if [[ "$STDIN_PASS" = "1" ]]; then IFS= read -r PASS || die "senha ausente na entrada padrão"; fi
sign_io() { # executa o signer repassando a senha pela entrada padrão, ou deixa o terminal perguntar
  if [[ "$STDIN_PASS" = "1" ]]; then printf '%s\n' "$PASS" | "$SIGNER" "$@" --passphrase-stdin --yes
  else "$SIGNER" "$@"; fi
}

WORK="$(mktemp -d "${TMPDIR:-/tmp}/verity-registry.XXXXXX")"
trap 'rm -rf -- "$WORK"' EXIT

if [[ "$MODE" = "init" ]]; then
  [[ ! -e "$PRIVATE" ]] || die "já existe uma chave em $PRIVATE; ela nunca é sobrescrita. Use sem --init"
  [[ ! -e "$CURRENT" ]] || die "já existe $CURRENT; para renovar, rode sem --init"
  info "== Gerando a chave Ed25519 do registro (cifrada, fora do repositório)"
  if [[ "$STDIN_PASS" = "1" ]]; then
    printf '%s\n' "$PASS" | "$SIGNER" keygen --private-key "$PRIVATE" --public-key "$PUBLIC" \
      --passphrase-stdin
  else
    "$SIGNER" keygen --private-key "$PRIVATE" --public-key "$PUBLIC"
  fi
  py - "$PUBLIC" "$TEMPLATE" "$ANCHORS" <<'PY'
import json, sys
public = json.load(open(sys.argv[1]))
template = json.load(open(sys.argv[2]))
anchors = {"registry_id": template["registry_id"], "trust_epoch": template["trust_epoch"],
           "keys": [{**public, "status": "ACTIVE"}]}
json.dump(anchors, open(sys.argv[3], "w"), indent=2)
open(sys.argv[3], "a").write("\n")
PY
  info "âncoras (só a chave PÚBLICA) gravadas em $ANCHORS"
else
  [[ -f "$PRIVATE" ]] && [[ -f "$PUBLIC" ]] || die "chave não encontrada em $KEY_DIR. Primeira vez? Use --init"
  [[ -f "$ANCHORS" ]] || die "âncoras ausentes: $ANCHORS"
  py - "$PUBLIC" "$ANCHORS" <<'PY' || exit 1
import json, sys
key_id = json.load(open(sys.argv[1]))["key_id"]
anchors = json.load(open(sys.argv[2]))
if key_id not in {k["key_id"] for k in anchors["keys"]}:
    sys.exit("ERRO: a chave de --key-dir não consta das âncoras de deploy. Trocar de chave é rotação, "
             "que tem procedimento próprio (ADR-0014); este script não rotaciona.")
PY
fi

info "== Montando o registro (a validade começa agora e dura $HOURS h)"
PREVIOUS_ARGS=()
if [[ -f "$CURRENT" ]]; then PREVIOUS_ARGS=(--previous "$CURRENT"); fi
HOURS="$HOURS" py - "$TEMPLATE" "$CURRENT" "$PUBLIC" "$WORK/payload.json" <<'PY'
import json, os, sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trust_core import REGISTRY_PREFIX, document_hash, signing_input

template = json.load(open(sys.argv[1]))
current = json.load(open(sys.argv[2])) if Path(sys.argv[2]).exists() else None
public = json.load(open(sys.argv[3]))
now = datetime.now(UTC).replace(microsecond=0)
fmt = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
window = {"not_before": fmt(now), "expires_at": fmt(now + timedelta(hours=int(os.environ["HOURS"])))}
payload = {
    "schema_version": "1", "registry_id": template["registry_id"],
    "trust_epoch": template["trust_epoch"],
    "sequence": current["payload"]["sequence"] + 1 if current else 1,
    "issued_at": fmt(now), **window, "key_id": public["key_id"],
    "previous_document_hash": document_hash(signing_input(REGISTRY_PREFIX, current["payload"]))
                              if current else "",
    "code_prefixes": template["code_prefixes"],
    "entries": [{**entry, **window} for entry in template["entries"]],
}
json.dump(payload, open(sys.argv[4], "w"), ensure_ascii=False)
PY

info "== Assinando (o Offline Signer mostra o resumo e pede a confirmação)"
info "   Tenha a senha à mão: o signer recusa um registro cujo início tenha mais de 60 s."
if ! sign_io sign --input "$WORK/payload.json" --key "$PRIVATE" --output "$WORK/registry.json" \
  --log "$KEY_DIR/signatures.jsonl" "${PREVIOUS_ARGS[@]}"; then
  die "assinatura não concluída; nada foi alterado. Se levou mais de 60 s para confirmar, rode de novo."
fi

info "== Verificando a assinatura com a chave pública"
"$SIGNER" verify --input "$WORK/registry.json" --public-key "$PUBLIC"

mkdir -p "$DEPLOY_DIR"
cp "$WORK/registry.json" "$CURRENT.new"
mv -f "$CURRENT.new" "$CURRENT" # troca atômica: nunca fica um arquivo pela metade
SEQ="$(py -c 'import json,sys; print(json.load(open(sys.argv[1]))["payload"]["sequence"])' "$CURRENT")"
UNTIL="$(py -c 'import json,sys; print(json.load(open(sys.argv[1]))["payload"]["expires_at"])' "$CURRENT")"
ADD_FILES="deploy/registry/registry.json" # no --init, as âncoras também precisam ser commitadas
if [[ "$MODE" == "init" ]]; then ADD_FILES="$ADD_FILES deploy/registry/anchors.json"; fi

cat <<EOF

Registro gravado em $CURRENT
  sequência $SEQ, válido até $UNTIL ($HOURS h)

Próximos passos (a chave privada não sai da sua estação):
  git add $ADD_FILES
  git commit -m "chore(registry): renew signed registry (sequence $SEQ)"
  git push        # o push dispara o deploy no Render
  curl -s https://<seu-servico>.onrender.com/api/v1/registry/current   # confira a sequência
EOF
