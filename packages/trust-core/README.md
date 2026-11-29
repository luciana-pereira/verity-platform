# trust-core

Pacote puro compartilhado por `apps/backend` e pelo futuro `signer/` (ADR-0013, DR-06, `.kiro/steering/60-signer.md`). Usa só a biblioteca padrão do Python 3.12 e não importa rede, banco, framework web, `apps/backend` nem `signer/`.

Conteúdo atual:
- `trust_core.jcs`: JSON Canonicalization Scheme (RFC 8785). `canonicalize(valor)` e `canonicalize_json(texto)` devolvem bytes UTF-8. Inteiros fora de ±(2^53 − 1) são recusados (I-JSON); use string para números grandes.
- `test-vectors/jcs/`: vetores de referência (ver `SOURCES.md`). Os vetores de `rfc8785-cyberphone/` são de terceiros, sob Apache License 2.0, e não seguem a licença MIT do repositório.

A verificação Ed25519 entra em fatia futura.

Testes: executados pelo ambiente do backend (`cd apps/backend && uv run pytest`), que inclui `tests/` deste pacote.
