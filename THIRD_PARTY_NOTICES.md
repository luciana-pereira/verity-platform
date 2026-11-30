# Third-party notices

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
Versões, hashes e origem (PyPI) em `apps/backend/uv.lock` (Q-DEP-1, Q-DEP-3, Q-DEP-4). As dependências não são copiadas para o repositório; são instaladas pelo `uv` a partir do lock. Licenças lidas dos metadados dos pacotes instalados (`License-Expression` ou classificadores); `colorama` só é instalado no Windows. "execução" = dependência direta ou transitiva de `[project].dependencies`; "desenvolvimento" = grupo `dev` (testes, lint e tipos), fora da aplicação em execução.

| Pacote | Versão | Licença | Uso |
|---|---|---|---|
| ada-url | 4.1.1 | Apache-2.0 | execução |
| alembic | 1.20.1 | MIT | execução |
| annotated-doc | 0.0.7 | MIT | execução |
| annotated-types | 0.8.0 | MIT | execução |
| anyio | 4.16.0 | MIT | execução |
| ast-serialize | 0.13.1 | MIT | desenvolvimento |
| certifi | 2026.11.20 | MPL-2.0 | desenvolvimento |
| cffi | 2.1.1 | MIT-0 | execução |
| click | 8.5.1 | BSD-3-Clause | execução |
| colorama | 0.4.6 | BSD-3-Clause | desenvolvimento |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | execução |
| fastapi | 0.165.0 | MIT | execução |
| h11 | 0.16.0 | MIT | execução |
| httpcore | 1.0.9 | BSD-3-Clause | desenvolvimento |
| httpx | 0.28.1 | BSD-3-Clause | desenvolvimento |
| idna | 3.20 | BSD-3-Clause | execução |
| iniconfig | 2.3.1 | MIT | desenvolvimento |
| librt | 0.17.0 | MIT | desenvolvimento |
| mako | 1.4.3 | MIT | execução |
| markupsafe | 3.0.4 | BSD-3-Clause | execução |
| mypy | 2.4.1 | MIT | desenvolvimento |
| mypy-extensions | 1.2.0 | MIT | desenvolvimento |
| opentelemetry-api | 1.45.2 | Apache-2.0 | execução |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | desenvolvimento |
| pathspec | 1.1.1 | MPL-2.0 | desenvolvimento |
| pluggy | 1.7.0 | MIT | desenvolvimento |
| pycparser | 3.12 | BSD-3-Clause | execução |
| pydantic | 2.14.4 | MIT | execução |
| pydantic-core | 2.50.5 | MIT | execução |
| pydantic-settings | 2.16.3 | MIT | execução |
| pygments | 2.21.0 | BSD-2-Clause | desenvolvimento |
| pytest | 9.2.0 | MIT | desenvolvimento |
| python-dotenv | 1.2.4 | BSD-3-Clause | execução |
| ruff | 0.17.6 | MIT | desenvolvimento |
| sqlalchemy | 2.1.9 | MIT | execução |
| starlette | 1.10.0 | BSD-3-Clause | execução |
| typing-extensions | 4.16.0 | PSF-2.0 | execução |
| typing-inspection | 0.4.5 | MIT | execução |
| uvicorn | 0.54.0 | BSD-3-Clause | execução |

## Dependências Python do Offline Signer
Versões, hashes e origem (PyPI) em `signer/uv.lock`, mesmas versões fixadas do backend (Q-DEP-1, Q-DEP-3). Instaladas pelo `uv` a partir do lock, fora do repositório.

| Pacote | Versão | Licença | Uso |
|---|---|---|---|
| ast-serialize | 0.13.1 | MIT | desenvolvimento |
| cffi | 2.1.1 | MIT-0 | execução |
| colorama | 0.4.6 | BSD-3-Clause | desenvolvimento |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | execução |
| iniconfig | 2.3.1 | MIT | desenvolvimento |
| librt | 0.17.0 | MIT | desenvolvimento |
| mypy | 2.4.1 | MIT | desenvolvimento |
| mypy-extensions | 1.2.0 | MIT | desenvolvimento |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | desenvolvimento |
| pathspec | 1.1.1 | MPL-2.0 | desenvolvimento |
| pluggy | 1.7.0 | MIT | desenvolvimento |
| pycparser | 3.12 | BSD-3-Clause | execução |
| pygments | 2.21.0 | BSD-2-Clause | desenvolvimento |
| pytest | 9.2.0 | MIT | desenvolvimento |
| ruff | 0.17.6 | MIT | desenvolvimento |
| typing-extensions | 4.16.0 | PSF-2.0 | desenvolvimento |

`pip-audit` 2.10.1 é executado via `uvx` e não faz parte do lock. Nenhum asset de terceiros (imagens, fontes, mascote) está incluído nesta entrega.
