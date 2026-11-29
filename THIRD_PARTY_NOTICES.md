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

## Wycheproof: vetores Ed25519
- Arquivo: `packages/trust-core/test-vectors/ed25519/wycheproof/ed25519_test.json`.
- Origem: https://github.com/C2SP/wycheproof (`testvectors_v1/`, commit `65ca494727a52944c204441c860b039e6786b99b`), sem modificação.
- Uso: testes de conformidade da verificação Ed25519; não são distribuídos em runtime.
- Licença: Apache License 2.0, texto integral em `packages/trust-core/test-vectors/ed25519/wycheproof/UPSTREAM-LICENSE`. O projeto de origem não tem `NOTICE`.
- Detalhes e SHA-256: `packages/trust-core/test-vectors/ed25519/SOURCES.md`.

## web-platform-tests e Unicode: vetores WHATWG URL e IDNA
- Arquivos: `apps/backend/tests/vectors/wpt/IdnaTestV2.json`, `toascii.json` e `urltestdata.json`.
- Origem: https://github.com/web-platform-tests/wpt (`url/resources/`, commit `7171919fcff069da8967607ec3729a326542a851`), sem modificação.
- Uso: testes de compatibilidade do parser de URL e IDNA; não são distribuídos em runtime.
- Licenças: 3-Clause BSD (web-platform-tests contributors), texto em `apps/backend/tests/vectors/wpt/UPSTREAM-LICENSE.md`; `IdnaTestV2.json` deriva dos dados de teste do Unicode, sob Unicode License v3, texto em `apps/backend/tests/vectors/wpt/UNICODE-LICENSE.txt`.
- Detalhes e SHA-256: `apps/backend/tests/vectors/wpt/SOURCES.md`.

## Unicode 15.0.0: dados de confusáveis e scripts (runtime)
- Arquivos: `apps/backend/src/verity/trust/infrastructure/unicode_data/confusables.txt`, `Scripts.txt`, `ScriptExtensions.txt` e `PropertyValueAliases.txt`.
- Origem: https://www.unicode.org/Public/15.0.0/ (UCD) e https://www.unicode.org/Public/security/15.0.0/ (UTS #39), sem modificação.
- Uso: em runtime, pelos sinais `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` (D-2B-3).
- Licença: Unicode License v3, texto em `apps/backend/src/verity/trust/infrastructure/unicode_data/UNICODE-LICENSE.txt`.
- Detalhes e SHA-256: `apps/backend/src/verity/trust/infrastructure/unicode_data/SOURCES.md`.

## Dependências Python do backend
Versões, hashes e origem em `apps/backend/uv.lock` (Q-DEP-1). Inventário de licenças pendente para a publicação pública.
