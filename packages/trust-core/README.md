# trust-core

Pacote puro compartilhado por `apps/backend` e pelo futuro `signer/` (ADR-0013, DR-06, `docs/delivery/engineering-rules.md` §7). Depende só da biblioteca padrão do Python 3.12 e de `cryptography`; não importa rede, banco, framework web, `apps/backend` nem `signer/`.

Conteúdo atual:
- `trust_core.jcs`: JSON Canonicalization Scheme (RFC 8785). `canonicalize(valor)` e `canonicalize_json(texto)` devolvem bytes UTF-8. Inteiros fora de ±(2^53 − 1) são recusados (I-JSON); use string para números grandes.
- `trust_core.ed25519.verify`: verificação Ed25519 via `cryptography` (Q-DEP-3). Não há operação com chave privada.
- `trust_core.envelope`: bytes assinados (prefixo + 0x0A + JCS), `key_id`, `document_hash` e base64url canônico (D-F2-2).
- `test-vectors/jcs/`, `test-vectors/ed25519/`, `test-vectors/registry/v1/`: vetores (ver o `SOURCES.md` de cada um). Os vetores de `rfc8785-cyberphone/` e `wycheproof/` são de terceiros, sob Apache License 2.0, e não seguem a licença MIT do repositório.

Testes: executados pelo ambiente do backend (`cd apps/backend && uv run pytest`), que inclui `tests/` deste pacote.
