# Third-party notices

O código deste repositório é distribuído sob a licença MIT (`LICENSE`). Os itens abaixo são de terceiros e mantêm a licença de origem.

## Classificação perante o edital (itens 9.5 e 13.5)
Esclarecimento da organização de 03/12/2026 (`docs/compliance/license-audit.md`, seção 0). Isto não é parecer jurídico.
- A vedação alcança **componentes incorporados à Solução**. Nas tabelas, "execução" marca o que vai na imagem publicada ou no `dist/` do frontend.
- Ferramentas usadas só em desenvolvimento, compilação e testes locais ("desenvolvimento" nas tabelas) podem ser usadas, desde que não sejam incorporadas nem distribuídas e sejam declaradas com sua licença, como nesta lista. É o caso das dependências MPL-2.0 (`certifi`, `pathspec`, `lightningcss`), que ficam fora da imagem e do `dist/`.
- **LGPL:** `psycopg` e `psycopg-binary` 3.3.9 (LGPL-3.0-only) são componentes de execução. A LGPL é copyleft fraco, não licença permissiva. Segundo a interpretação comunicada pela organização, ela não está entre as licenças vedadas, e o uso foi mantido como biblioteca, sem modificação.
- **ODbL:** a licença dos dados abertos da CVM e do Banco Central (seção ao fim) não foi tratada pelo esclarecimento. Por decisão do projeto (D-ODBL-1, 2026-12-05), a base derivada desses dados fica sob ODbL 1.0, separada do restante; a licença MIT do código não muda. Validação jurídica pendente (`docs/compliance/odbl-cvm-bcb-matrix.md`).
- **MPL-2.0 em execução:** a cópia da Public Suffix List (seção "Public Suffix List") vai na imagem publicada, como arquivo de dados sem modificação. A organização confirmou expressamente: "É permitido utilizar e distribuir a Public Suffix List sob MPL-2.0." (`docs/compliance/license-audit.md`, seção 0 e P-8). A confirmação vale para esse componente; não se estende a outras licenças.
- O OWASP Juice Shop é usado só no laboratório isolado e não é incorporado nem distribuído com a Solução.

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
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | desenvolvimento |
| pathspec | 1.1.1 | MPL-2.0 | desenvolvimento |
| pluggy | 1.7.0 | MIT | desenvolvimento |
| psycopg | 3.3.9 | LGPL-3.0-only | execução |
| psycopg-binary | 3.3.9 | LGPL-3.0-only (com bibliotecas nativas embutidas, ver abaixo) | execução |
| pycparser | 3.12 | BSD-3-Clause | execução |
| pycryptodome | 4.5.0 | BSD-2-Clause AND Unlicense AND MIT | execução (só Keccak-256, D-TX-DEP-1) |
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
| tzdata | 2026.6 | Apache-2.0 | execução (somente no Windows) |
| uvicorn | 0.54.0 | BSD-3-Clause | execução |

**PostgreSQL (ADR-0018).** O `psycopg` 3 e o `psycopg-binary` (LGPL-3.0-only) são usados como bibliotecas, sem modificação. O wheel binário embute `libpq` (PostgreSQL License) e as bibliotecas que ela carrega (OpenSSL, Kerberos, LDAP e outras), cada uma com a licença do próprio projeto; os textos estão nos metadados do pacote instalado (`dist-info/licenses`). Quem redistribuir a imagem do backend deve manter esses avisos. O código-fonte do psycopg está em https://github.com/psycopg/psycopg. `tzdata` só é instalado no Windows (dependência condicional do psycopg); a licença informada é a do projeto, sem verificação por instalação local. O `packaging` do backend voltou da 26.4 para a 26.3 porque a 26.4 foi publicada depois da data de corte `exclude-newer` do projeto (Q-DEP-1); é dependência só de desenvolvimento.

## Simulador EVM isolado (`apps/evm-simulator`, ADR-0024)
- **Anvil (Foundry 1.5.1-stable)**, MIT OR Apache-2.0, https://github.com/foundry-rs/foundry. O binário vem da imagem `ghcr.io/foundry-rs/foundry@sha256:043752653d5be351c71709091b3db97c4421c907eb40ea294195e7f532aadf46` e **vai na imagem do simulador** (componente incorporado, licença permissiva).
- **solc 0.8.28** (compilador Solidity), GPL-3.0, imagem `ethereum/solc@sha256:b3b83d65e1eae916b58e0c19b9051afa7ffc93e00f8210196639dee794a2a98a`. É **ferramenta de build**: compila `contracts/DemoToken.sol` num estágio separado e não vai para a imagem final. Só o bytecode gerado entra. Declarado conforme o esclarecimento de 03/12/2026 sobre ferramentas de compilação.
- `DemoToken.sol`: código próprio, MIT.
- Dependências Python: as mesmas versões e licenças já listadas para o backend (`fastapi`, `uvicorn`, `httpx`, `pycryptodome` e transitivas), fixadas em `apps/evm-simulator/uv.lock`; `pytest`, `ruff` e `mypy` só no estágio de teste.

## Sourcify API v2 (serviço externo opcional, ADR-0021)
- **Nenhuma dependência nova:** o adaptador usa a biblioteca padrão e o transporte já existente do cliente EVM.
- **Serviço:** Sourcify (Argot Collective), em `https://sourcify.dev/server/v2/`. Ele é chamado em tempo de execução só se `SOURCIFY_ENABLED=true` (padrão `false`) e não é incorporado nem distribuído.
- **Uso justo:** a VERITY segue as regras da documentação oficial: sem varredura, só os campos necessários, `User-Agent` identificável, respostas reaproveitadas e espera depois de 429 ou 5xx.
- **Conteúdo:** a ABI e o bytecode recebidos são usados só para exibir a decodificação auxiliar de uma consulta. Eles não são redistribuídos nem gravados fora do cache em memória.

## Gemini API (serviço externo opcional, ADR-0008 e ADR-0020, emendas de 2026-12-04)
- **Nenhuma dependência nova:** o adaptador usa só a biblioteca padrão do Python (`http.client`, `ssl`, `json`). Nenhum SDK do Google foi adicionado ao `uv.lock`.
- **Serviço:** Gemini API (Google), acessado em `generativelanguage.googleapis.com`. Ele não é incorporado nem distribuído com a Solução; é um serviço chamado em tempo de execução, só se ativado (`GEMINI_API_ENABLED=true`, desligado por padrão).
- **Termos aplicáveis:** Google APIs Terms of Service, Gemini API Additional Terms of Service (https://aistudio.google.com/docs/terms) e a Generative AI Prohibited Use Policy.
  - No uso gratuito, o conteúdo enviado e as respostas podem ser usados pelo Google para melhorar seus produtos, e revisores humanos podem lê-los.
  - A VERITY envia só códigos enumerados (`docs/operations/lina-ai-summary.md`).
- **Conteúdo gerado:** o Google não reivindica propriedade sobre o conteúdo gerado. O texto aparece rotulado como IA e não substitui o resultado determinístico.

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

## Mascote Lina: kit oficial do Hacklab Glina (runtime do frontend)
- Arquivos: os 10 PNGs de `apps/frontend/src/assets/lina/` (`lina-alerta.png`, `lina-bracos-cruzados.png`, `lina-cofrinho.png`, `lina-comemorando.png`, `lina-comparando.png`, `lina-explicando.png`, `lina-ola.png`, `lina-pensando.png`, `lina-prancheta.png`, `lina-rosto.png`), além de `LEIA-ME.txt` e `SOURCES.md`.
- Origem: kit oficial distribuído aos participantes do Hacklab Glina 2026 (`Lina_kit_Hacklab_Glina.zip`, pasta `Lina/`), copiado sem nenhuma modificação: sem recorte, redimensionamento, compressão, recoloração ou edição. SHA-256 de cada arquivo em `apps/frontend/src/assets/lina/SOURCES.md`; o teste `apps/frontend/src/test/Lina.test.tsx` compara os arquivos com esses valores.
- Uso: pose escolhida de forma determinística pelo contexto da tela (ADR-0007). O build copia os bytes sem alteração para `dist/assets/`.
- Termos: os do próprio kit, em `apps/frontend/src/assets/lina/LEIA-ME.txt` (cópia do original; SHA-256 `dfafde006079c6684f17ea5dd7ee9e5ab569c26f9ab56a44bd95c666b5d80602`). Eles autorizam o uso da Lina em projetos do Hacklab e pedem que proporções e cores sejam mantidas.
- Licença: **não é a MIT do repositório**. Os arquivos da Lina não são relicenciados e não podem ser reutilizados fora do Hacklab com base na `LICENSE` deste repositório.

## Laboratório de segurança (D-10): OWASP Juice Shop
- Alvo isolado do laboratório (`lab/`, ADR-0006 revisado, decisão D-LAB-1): imagem oficial
  `bkimminich/juice-shop@sha256:2765a26de7647609099a338d5b7f61085d95903c8703bb70f03fcc4b12f0818d`
  (`v19.0.0`), de https://hub.docker.com/r/bkimminich/juice-shop. Nenhum código-fonte do Juice
  Shop entra neste repositório; só a referência à imagem, fixada por digest, em
  `lab/compose.yaml`.
- Projeto: [OWASP Juice Shop](https://owasp.org/www-project-juice-shop/), mantido pela OWASP
  Foundation. Copyright © Bjoern Kimminich e colaboradores do OWASP Juice Shop, 2014–presente.
  Licença do código-fonte do projeto: MIT (não aplicável aqui, por não haver código copiado).
- Uso: aplicação deliberadamente vulnerável, usada só para reproduzir achados de segurança
  documentados publicamente, dentro de uma rede Docker isolada sem saída para a internet
  (`lab/README.md`). Nenhum dado real; nenhuma modificação à imagem.

## Dependências npm do frontend
Versões, hashes de integridade e origem (registro npm) em `apps/frontend/package-lock.json`, instalado por `npm ci` (Node 24). As dependências não são copiadas para o repositório. Licenças lidas do campo `license` de cada pacote no lockfile (138 pacotes). "execução" = incluído no build servido ao navegador (`react`, `react-dom` e `scheduler`, todos MIT); "desenvolvimento" = testes, tipos, compilação e empacotamento, fora do build. Pacotes marcados "opcional por plataforma" são binários nativos instalados só no sistema correspondente. A única licença com copyleft fraco (MPL-2.0, por arquivo) está em pacotes de desenvolvimento, sem código no build. O build (`dist/`) não é versionado.

| Pacote | Versão | Licença | Uso |
|---|---|---|---|
| @babel/code-frame | 7.29.7 | MIT | desenvolvimento |
| @babel/helper-validator-identifier | 7.29.7 | MIT | desenvolvimento |
| @babel/runtime | 7.29.16 | MIT | desenvolvimento |
| @emnapi/core | 2.0.0-beta.2 | MIT | desenvolvimento (opcional por plataforma) |
| @emnapi/runtime | 2.0.0-beta.2 | MIT | desenvolvimento (opcional por plataforma) |
| @emnapi/wasi-threads | 2.2.0 | MIT | desenvolvimento (opcional por plataforma) |
| @exodus/bytes | 1.16.0 | MIT | desenvolvimento |
| @jridgewell/resolve-uri | 3.1.3 | MIT | desenvolvimento |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT | desenvolvimento |
| @jridgewell/trace-mapping | 0.3.31 | MIT | desenvolvimento |
| @napi-rs/wasm-runtime | 1.2.6 | MIT | desenvolvimento (opcional por plataforma) |
| @oxc-project/types | 0.156.0 | MIT | desenvolvimento |
| @rolldown/binding-android-arm-eabi | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-android-arm64 | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-darwin-arm64 | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-darwin-x64 | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-freebsd-x64 | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-arm-gnueabihf | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-arm64-gnu | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-arm64-musl | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-ppc64-gnu | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-s390x-gnu | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-x64-gnu | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-linux-x64-musl | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-openharmony-arm64 | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-wasm32-wasi | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-win32-arm64-msvc | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/binding-win32-x64-msvc | 1.2.19 | MIT | desenvolvimento (opcional por plataforma) |
| @rolldown/pluginutils | 1.1.1 | MIT | desenvolvimento |
| @testing-library/dom | 10.4.2 | MIT | desenvolvimento |
| @testing-library/react | 16.3.3 | MIT | desenvolvimento |
| @tybys/wasm-util | 0.10.5 | MIT | desenvolvimento (opcional por plataforma) |
| @types/aria-query | 5.0.4 | MIT | desenvolvimento |
| @types/chai | 5.2.3 | MIT | desenvolvimento |
| @types/deep-eql | 4.0.2 | MIT | desenvolvimento |
| @types/estree | 1.0.11 | MIT | desenvolvimento |
| @types/react | 19.3.0 | MIT | desenvolvimento |
| @types/react-dom | 19.3.0 | MIT | desenvolvimento |
| @typescript/typescript-aix-ppc64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-darwin-arm64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-darwin-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-freebsd-arm64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-freebsd-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-arm | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-arm64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-loong64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-mips64el | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-ppc64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-riscv64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-s390x | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-linux-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-netbsd-arm64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-netbsd-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-openbsd-arm64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-openbsd-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-sunos-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-win32-arm64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @typescript/typescript-win32-x64 | 7.0.2 | Apache-2.0 | desenvolvimento (opcional por plataforma) |
| @vitejs/plugin-react | 6.3.0 | MIT | desenvolvimento |
| @vitest/mocker | 5.1.1 | MIT | desenvolvimento |
| @vitest/spy | 5.1.1 | MIT | desenvolvimento |
| ansi-regex | 5.0.1 | MIT | desenvolvimento |
| ansi-styles | 5.2.0 | MIT | desenvolvimento |
| aria-query | 5.3.0 | Apache-2.0 | desenvolvimento |
| assertion-error | 2.0.1 | MIT | desenvolvimento |
| bcp-47 | 2.1.2 | MIT | desenvolvimento |
| bcp-47-match | 2.0.3 | MIT | desenvolvimento |
| chai | 6.3.0 | MIT | desenvolvimento |
| csstype | 3.2.4 | MIT | desenvolvimento |
| data-urls | 8.0.0 | MIT | desenvolvimento |
| decimal.js | 10.6.0 | MIT | desenvolvimento |
| dequal | 2.0.3 | MIT | desenvolvimento |
| detect-libc | 2.1.2 | Apache-2.0 | desenvolvimento |
| dom-accessibility-api | 0.5.16 | MIT | desenvolvimento |
| entities | 9.0.0 | BSD-2-Clause | desenvolvimento |
| es-module-lexer | 2.3.2 | MIT | desenvolvimento |
| estree-walker | 3.0.3 | MIT | desenvolvimento |
| expect-type | 1.4.0 | Apache-2.0 | desenvolvimento |
| fdir | 6.5.0 | MIT | desenvolvimento |
| fsevents | 2.3.3 | MIT | desenvolvimento (opcional por plataforma) |
| html-encoding-sniffer | 7.0.0 | MIT | desenvolvimento |
| is-alphabetical | 2.0.1 | MIT | desenvolvimento |
| is-alphanumerical | 2.0.1 | MIT | desenvolvimento |
| is-decimal | 2.0.1 | MIT | desenvolvimento |
| is-potential-custom-element-name | 1.0.1 | MIT | desenvolvimento |
| js-tokens | 4.0.0 | MIT | desenvolvimento |
| jsdom | 31.0.1 | MIT | desenvolvimento |
| lightningcss | 1.33.0 | MPL-2.0 | desenvolvimento |
| lightningcss-android-arm64 | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-darwin-arm64 | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-darwin-x64 | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-freebsd-x64 | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-linux-arm-gnueabihf | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-linux-arm64-gnu | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-linux-arm64-musl | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-linux-x64-gnu | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-linux-x64-musl | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-win32-arm64-msvc | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lightningcss-win32-x64-msvc | 1.33.0 | MPL-2.0 | desenvolvimento (opcional por plataforma) |
| lru-cache | 11.5.4 | BlueOak-1.0.0 | desenvolvimento |
| lz-string | 1.5.0 | MIT | desenvolvimento |
| magic-string | 1.4.5 | MIT | desenvolvimento |
| nanoid | 3.3.20 | MIT | desenvolvimento |
| obug | 3.0.0 | MIT | desenvolvimento |
| parse5 | 8.1.1 | MIT | desenvolvimento |
| parse5-parser-stream | 8.1.1 | MIT | desenvolvimento |
| picocolors | 1.1.1 | ISC | desenvolvimento |
| picomatch | 4.0.7 | MIT | desenvolvimento |
| postcss | 8.5.34 | MIT | desenvolvimento |
| pretty-format | 27.5.1 | MIT | desenvolvimento |
| punycode | 2.3.1 | MIT | desenvolvimento |
| react | 19.3.1 | MIT | execução |
| react-dom | 19.3.1 | MIT | execução |
| react-is | 17.0.2 | MIT | desenvolvimento |
| rolldown | 1.2.19 | MIT | desenvolvimento |
| saxes | 6.0.0 | ISC | desenvolvimento |
| scheduler | 0.28.0 | MIT | execução |
| source-map-js | 1.3.0 | BSD-3-Clause | desenvolvimento |
| std-env | 4.3.0 | MIT | desenvolvimento |
| tinybench | 6.2.5 | MIT | desenvolvimento |
| tinyexec | 1.4.0 | MIT | desenvolvimento |
| tinyglobby | 0.2.17 | MIT | desenvolvimento |
| tldts | 7.6.4 | MIT | desenvolvimento |
| tldts-core | 7.6.4 | MIT | desenvolvimento |
| tough-cookie | 6.1.0 | BSD-3-Clause | desenvolvimento |
| tr46 | 7.0.0 | MIT | desenvolvimento |
| tslib | 2.9.1 | 0BSD | desenvolvimento (opcional por plataforma) |
| typescript | 7.0.2 | Apache-2.0 | desenvolvimento |
| undici | 8.14.0 | MIT | desenvolvimento |
| vite | 8.3.8 | MIT | desenvolvimento |
| vitest | 5.1.1 | MIT | desenvolvimento |
| w3c-xmlserializer | 6.0.0 | MIT | desenvolvimento |
| webidl-conversions | 8.0.1 | BSD-2-Clause | desenvolvimento |
| whatwg-mimetype | 5.0.0 | MIT | desenvolvimento |
| whatwg-url | 17.3.0 | MIT | desenvolvimento |
| why-is-node-running | 3.2.1 | MIT | desenvolvimento |
| xml-name-validator | 5.0.0 | Apache-2.0 | desenvolvimento |
| xmlchars | 2.2.0 | MIT | desenvolvimento |

`pip-audit` 2.10.1 é executado via `uvx` e não faz parte do lock. Nenhuma fonte de terceiros está incluída: o frontend usa fontes do sistema. As imagens de terceiros são somente as da Lina, descritas acima. `npm audit` e `pip-audit` são executados manualmente e não fazem parte dos locks.
## Public Suffix List
- Arquivo: `apps/backend/src/verity/trust/domain/data/public_suffix_list.dat`, cópia sem modificação, incluída na imagem publicada (componente de execução).
- Origem: https://publicsuffix.org/list/public_suffix_list.dat, obtida em 2026-12-05.
- Versão: `2026-12-04_14-00-15_UTC`, commit `ac5bc7fb4ad642a1911190bed1d4d059e7db1ed0`, SHA-256 `e9de58df2a953240db833fd0a7d7c173ac75e5b3c09a69e93cd85ca0b76eeb2c`.
- Licença: Mozilla Public License 2.0, conferida no cabeçalho do arquivo na fonte oficial: "This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/." O aviso é mantido no arquivo.
- Copyright: contribuidores da Public Suffix List (https://publicsuffix.org/; repositório https://github.com/publicsuffix/list). O arquivo não traz linha de copyright própria além do aviso MPL.
- Uso: cálculo do domínio registrável (`registrable.py`), sem download em execução. Atualização por `scripts/update-public-suffix-list.py` (`docs/operations/entity-identification.md`, seção "Sufixos públicos").
- A MPL-2.0 vale só para esse arquivo; o código da VERITY continua sob MIT.

## Dados abertos da CVM e do Banco Central
- Conjuntos:
  - CVM, Participantes Intermediários: Informação Cadastral, https://dados.cvm.gov.br/dataset/intermed-cad;
  - CVM, Cias Abertas: Informação Cadastral, https://dados.cvm.gov.br/dataset/cia_aberta-cad;
  - BCB (Deorf), Processos de autorização, https://dadosabertos.bcb.gov.br/dataset/processos-de-autorizacao.
- Licença das fontes: Open Data Commons Open Database License (ODbL) 1.0, `license_id` `odc-odbl` na API CKAN, conferido em 2026-12-02, 2026-12-03 e 2026-12-05. Texto: https://opendatacommons.org/licenses/odbl/1-0/.
- Uso: a VERITY baixa os conjuntos pelo ETL e mantém uma base derivada (`trust_reg_entities`), separada das tabelas próprias. Nenhum dado das fontes está no repositório; os testes usam fixtures sintéticas.
- **Base derivada sob ODbL 1.0** (D-ODBL-1): disponível em `GET /api/v1/regulatory/derived-database` (manifesto) e `GET /api/v1/regulatory/derived-database/package.zip` (base inteira, método de geração e aviso). Só essa base fica sob ODbL; o código e as demais tabelas da VERITY não.
- Atribuição nas respostas: cada correspondência traz órgão, conjunto, URL, licença e a frase "Contém informações de <conjunto> (<órgão>), disponibilizadas sob a Open Database License (ODbL) 1.0."
- Matriz, obrigações (4.3 a 4.7) e pendências jurídicas: `docs/compliance/odbl-cvm-bcb-matrix.md`. Detalhes das fontes: `docs/domain/regulatory-sources.md`.
