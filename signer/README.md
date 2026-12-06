# VERITY Offline Signer

CLI local que gera a chave Ed25519 do registro, valida e assina documentos de registro e verifica envelopes (ADR-0013; `docs/security/key-management.md` §2 a §6; `docs/delivery/engineering-rules.md` §7). Não acessa rede, banco nem a aplicação, e não importa `apps/backend` (DR-06). Bytes assinados, `key_id`, `document_hash`, base64url e a verificação Ed25519 vêm de `packages/trust-core/` (D-F2-2).

## Uso
Em `signer/`, depois de `uv sync --locked`:

```bash
bin/verity-signer keygen --private-key keys/registry-private.pem --public-key keys/registry-public.json
bin/verity-signer sign --input registry.json --key keys/registry-private.pem --output signed-registry.json [--previous anterior.json] [--log keys/signatures.jsonl]
bin/verity-signer verify --input signed-registry.json --public-key keys/registry-public.json
# renovação operacional (REGISTRY_RENEWAL): mesmo conteúdo, sequência +1, nova vigência
bin/verity-signer renew --current registry.json --anchors anchors.json --key keys/registry-private.pem \
  --output renewed.json --hours 24 --log keys/signatures.jsonl --unattended --passphrase-file /caminho/0600
# checkpoint de auditoria (AUDIT_CHECKPOINT): chave própria, nunca uma chave das âncoras do registro
bin/verity-signer checkpoint --request pedido.json --key keys/audit-private.pem \
  --registry-anchors anchors.json --output checkpoint.json [--previous checkpoint-anterior.json] \
  --unattended --passphrase-file /caminho/0600
bin/verity-signer verify-checkpoint --input checkpoint.json --public-key keys/audit-public.json
```
Perfis (`src/verity_signer/profiles.py`; ADR-0013, emenda de 2026-12-04):
- Cada comando tem um perfil fixo, e `authorize` recusa prefixo ou modo fora dele antes de abrir a chave.
- `sign` é publicação: exige cerimônia e nunca roda em modo automático.
- `renew` e `checkpoint` podem rodar sem custodiante, com `--unattended --passphrase-file`. O arquivo de senha precisa ser regular, `0600` e do usuário do signer.
- Transição, rotação e revogação de chave (`ROOT_CUSTODY`) não têm comando: seguem o ADR-0014.
- Toda assinatura é verificada com a chave pública antes de gravar.

- A chave privada é PKCS#8 PEM cifrada com senha (mínimo de 12 caracteres), gravada com permissão `0600`. Ela nunca é sobrescrita sem `--overwrite`.
- A senha é lida do terminal ou, com `--passphrase-stdin`, da primeira linha da entrada padrão. Ela nunca é lida de variável de ambiente nem de argumento. Com `--passphrase-stdin`, a confirmação precisa ser `--yes`; sem essa opção, o custodiante digita `ASSINAR` depois do resumo.
- A chave pública é exportada no formato das âncoras (`{"key_id", "public_key"}`); o `status` é definido na alteração de confiança (ADR-0014).
- Antes de assinar, o signer confere o schema v1, a validade máxima de 24 h (P-TR-01), a tolerância de 60 s (P-TR-03), se o documento está expirado, se o `key_id` corresponde à chave carregada e a coerência das entradas. Entradas `WALLET` (D-2B-7) exigem `chain_id` inteiro positivo e `normalized_value` com `0x` e 40 dígitos hexadecimais minúsculos, as mesmas regras que o backend aplica ao ler o registro (`trust/domain/schema.py`); a unicidade de entradas `ACTIVE` considera a rede, então a mesma carteira pode estar ativa em duas redes. Com `previous_document_hash`, exige `--previous` e confere a assinatura do anterior, o registro, a época, a `sequence` e o hash.
- Códigos de saída: `0` sucesso; `1` documento ou assinatura inválidos, ou recusa; `2` uso incorreto; `3` erro de arquivo, chave ou senha.

## Limitações
- Em sistemas sem permissões POSIX (Windows), a CLI avisa que não consegue aplicar `0600`; o arquivo precisa ser protegido pelo sistema operacional.
- MVP de demonstração: a cópia de recuperação cifrada em mídia separada (key-management.md §2) não é automatizada; com chave de teste, ela é opcional.
- Perfis implementados: publicação, renovação operacional e checkpoint de auditoria.
- Não implementados: declarações de chave (transição e revogação), rotação e pedido de assinatura preparado pelo backend para publicação.
- A separação entre renovação e custódia raiz é feita pelo software: com uma única chave do registro, quem obtiver a chave e a senha fora do signer não fica impedido pela criptografia. A separação criptográfica exige uma chave operacional distinta nas âncoras (ADR-0014).
- O schema v1 é verificado aqui de forma independente do backend (o signer não confia no backend). A compatibilidade é comprovada pelo vetor `registry/v1` e por `scripts/demo-offline-signer.sh`.

## Testes
`.venv/bin/python -m pytest`, `.venv/bin/ruff check .`, `.venv/bin/mypy`. Os testes usam só chaves efêmeras e registros sintéticos.
