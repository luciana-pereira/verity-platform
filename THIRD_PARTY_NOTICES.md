# Third-party notices

Preencher antes da publicação pública com nome, versão, licença, URL e uso de cada dependência e asset. Não assumir que todos os assets da mascote têm licença ampla fora do contexto do HackLab; seguir o kit e o edital.

O código deste repositório é distribuído sob a licença MIT (`LICENSE`). Os itens abaixo são de terceiros e mantêm a licença de origem.

## JSON Canonicalization Scheme: vetores de teste
- Arquivos: `packages/trust-core/test-vectors/jcs/rfc8785-cyberphone/input/*.json` e `packages/trust-core/test-vectors/jcs/rfc8785-cyberphone/output/*.json`.
- Origem: https://github.com/cyberphone/json-canonicalization (`testdata/`, commit `32a48195b9b20fe67b1795e39e4509f14d860b45`), sem modificação.
- Uso: testes de conformidade do `trust_core.jcs` (RFC 8785); não são distribuídos em runtime.
- Copyright 2018 Anders Rundgren.
- Licença: Apache License 2.0. Aviso original em `packages/trust-core/test-vectors/jcs/rfc8785-cyberphone/UPSTREAM-LICENSE`; texto integral em `packages/trust-core/test-vectors/jcs/rfc8785-cyberphone/LICENSE-2.0.txt`.
- Detalhes e SHA-256: `packages/trust-core/test-vectors/jcs/SOURCES.md`.

## Dependências Python do backend
Versões, hashes e origem em `apps/backend/uv.lock` (Q-DEP-1). Inventário de licenças pendente para a publicação pública.
