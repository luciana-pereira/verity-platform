#!/usr/bin/env bash
# Demonstração sintética do Offline Signer + backend VERITY (Fatia 3).
# Chave e registro sintéticos, gerados num diretório temporário fora do repositório.
# Pré-requisito: ambientes `signer/.venv` e `apps/backend/.venv` sincronizados com `uv sync`.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d /tmp/verity-signer-demo.XXXXXX)"
SIGNER="$REPO/signer/bin/verity-signer"
PASS="synthetic-demo-passphrase-$(date +%s)"   # sintética, descartada ao final
cd "$WORK"
step() { printf '\n== %s\n' "$1"; }

step "1. keygen (chave sintética, fora do repositório)"
printf '%s\n' "$PASS" | "$SIGNER" keygen --private-key keys/demo-private.pem \
  --public-key keys/demo-public.json --passphrase-stdin
stat -c 'permissão da chave privada: %a' keys/demo-private.pem
cat keys/demo-public.json

step "2. registro sintético com vigência a partir de agora"
KEY_ID="$("$REPO/signer/.venv/bin/python" -c 'import json;print(json.load(open("keys/demo-public.json"))["key_id"])')"
"$REPO/signer/.venv/bin/python" - "$KEY_ID" <<'EOF'
import json, sys
from datetime import UTC, datetime, timedelta
now = datetime.now(UTC).replace(microsecond=0)
f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
window = {"not_before": f(now), "expires_at": f(now + timedelta(hours=12))}
payload = {"schema_version": "1", "registry_id": "verity-demo", "trust_epoch": 1, "sequence": 1,
           "issued_at": f(now), **window, "key_id": sys.argv[1], "previous_document_hash": "",
           "code_prefixes": ["GLN"],
           "entries": [{"entry_id": "e-site", "channel_type": "URL_ORIGIN",
                        "normalized_value": "https://glina.example", "status": "ACTIVE", **window,
                        "display_label": "Portal sintético"}]}
json.dump(payload, open("registry.json", "w"), ensure_ascii=False, indent=2)
EOF
echo "registry.json criado"

step "3. sign (resumo + confirmação explícita --yes)"
printf '%s\n' "$PASS" | "$SIGNER" sign --input registry.json --key keys/demo-private.pem \
  --output signed-registry.json --log keys/signatures.jsonl --passphrase-stdin --yes

step "4. verify pelo Offline Signer"
"$SIGNER" verify --input signed-registry.json --public-key keys/demo-public.json

step "5. adulteração de um campo e verify pelo Offline Signer"
"$REPO/signer/.venv/bin/python" - <<'EOF'
import json
envelope = json.load(open("signed-registry.json"))
envelope["payload"]["entries"][0]["normalized_value"] = "https://glina-falso.example"
json.dump(envelope, open("tampered-registry.json", "w"), ensure_ascii=False, indent=2)
EOF
set +e
"$SIGNER" verify --input tampered-registry.json --public-key keys/demo-public.json
echo "exit code: $?"
set -e

step "6. backend VERITY: âncora com a chave pública, documento assinado e API de verificação"
cd "$REPO/apps/backend"
PYTHONPATH="src:../../packages/trust-core/src" .venv/bin/python - "$WORK" <<'EOF'
import json, sys
from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from verity.main import create_app
from verity.shared.config import Settings

work = Path(sys.argv[1])
public = json.loads((work / "keys/demo-public.json").read_text())
anchors = work / "anchors.json"
anchors.write_text(json.dumps({"registry_id": "verity-demo", "trust_epoch": 1,
                               "keys": [{**public, "status": "ACTIVE"}]}))
for name in ("signed-registry.json", "tampered-registry.json"):
    db = f"sqlite:///{work / (name + '.db')}"
    alembic = Config("alembic.ini"); alembic.attributes["database_url"] = db
    command.upgrade(alembic, "head")
    app = create_app(Settings(app_env="test", database_url=db, trust_anchors_path=anchors,
                              registry_document_path=work / name, log_level="WARNING"))
    client = TestClient(app)
    body = client.post("/api/v1/verifications",
                       json={"input_type": "URL_ORIGIN", "value": "https://glina.example"}).json()
    current = client.get("/api/v1/registry/current").status_code
    print(f"{name}: state={body['state']} reason_codes={body['reason_codes']} "
          f"registry_version={body['registry_version']} GET /registry/current={current}")
EOF

step "7. chave privada fora do repositório e do envelope"
cd "$WORK"
grep -c "PRIVATE KEY" signed-registry.json || echo "envelope: 0 ocorrências de PRIVATE KEY"
git -C "$REPO" status --porcelain --untracked-files=all | grep -E '\.pem|keys/' || echo "repositório: nenhuma chave"
cat keys/signatures.jsonl
rm -rf "$WORK"
echo "diretório temporário removido: $WORK"
