<p align="center">
  <!-- <img src="docs/assets/verity-banner.svg" alt="VERITY by OneMind" width="100%"> -->
  <img width="100%" alt="VERITY by OneMind" src="https://github.com/user-attachments/assets/1ab137df-54ef-48d1-b649-3a03fdba8f55" />

</p>

# VERITY by OneMind

[Português](README.md) | [English](README.en.md)

Plataforma de verificação de confiança digital e inteligência de transações.

| | |
|---|---|
| Demonstração | Interface: https://verity-platform-two.vercel.app</br> API: https://verity-vxp8.onrender.com |
| Licença | [MIT](LICENSE), com componentes de terceiros em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |

## O que é a VERITY

A VERITY ajuda pessoas a avaliar canais de comunicação institucionais antes de interagir com eles. Ela também identifica evidências técnicas sobre entidades digitais e explica o que uma operação em blockchain solicita antes da autorização.

A plataforma responde a três perguntas práticas:

- Este site, e-mail, telefone, código ou carteira pertence de fato à instituição?
- O que esta mensagem contém e para onde ela leva?
- O que esta transação vai autorizar ou movimentar, se for assinada?

## O problema

Golpes de falsificação imitam canais oficiais: domínios parecidos, e-mails com nomes de marcas, números de telefone e códigos de atendimento inventados. Para quem recebe a mensagem, é difícil distinguir o canal legítimo da imitação.

Em blockchain, o problema se repete na assinatura. A carteira mostra dados codificados, e uma autorização ilimitada de tokens pode parecer uma operação inofensiva.

A VERITY trata esses dois problemas com o mesmo método:

- **Evidências verificáveis:** cada resultado informa a fonte, a versão do registro e o horário da consulta.
- **Regras determinísticas:** autenticidade e risco são decididos por regras versionadas. Nenhum modelo de IA participa da decisão.
- **Incerteza explícita:** quando algo não pode ser confirmado, o resultado diz isso, em vez de presumir segurança.
- **Ausência não é acusação:** não constar do registro institucional não prova fraude. O resultado orienta a confirmação por um canal independente.

## Sumário

- [O que é a VERITY](#o-que-é-a-verity)
- [O problema](#o-problema)
- [Como a VERITY funciona](#como-a-verity-funciona)
  - [Verificação de canais institucionais](#verificação-de-canais-institucionais)
  - [Análise de mensagens e identificadores](#análise-de-mensagens-e-identificadores)
  - [Inteligência de transações EVM](#inteligência-de-transações-evm)
  - [Integridade do registro institucional](#integridade-do-registro-institucional)
  - [Lina, a assistente explicativa](#lina-a-assistente-explicativa)
- [Fluxos de utilização](#fluxos-de-utilização)
- [Arquitetura da solução](#arquitetura-da-solução)
- [Tecnologias utilizadas](#tecnologias-utilizadas)
- [Disponibilidade e limitações](#disponibilidade-e-limitações)
- [Como executar](#como-executar)
- [Testes e qualidade](#testes-e-qualidade)
- [Documentação complementar](#documentação-complementar)
- [Uso de IA no desenvolvimento](#uso-de-ia-no-desenvolvimento)
- [Licença](#licença)

## Como a VERITY funciona

### Verificação de canais institucionais

A pessoa informa um identificador: URL, domínio, e-mail, telefone, código de referência, carteira, selo de canal, código de sessão ou o conteúdo de um QR Code.

1. **Recebimento e identificação.** A entrada é classificada por tipo.
2. **Normalização e validação.** URLs e domínios seguem o padrão WHATWG e a IDNA (UTS #46); telefones seguem o formato E.164. Hosts por IP e entradas malformadas são recusados com o motivo.
3. **Consulta ao registro assinado.** O valor normalizado é comparado por correspondência exata com as entradas do registro institucional vigente.
4. **Resultado determinístico.** O registro produz um de três estados:
   - `RECOGNIZED`: o identificador consta de um registro válido e não revogado.
   - `NOT_RECOGNIZED`: o identificador não consta do registro, ou o canal foi revogado.
   - `UNABLE_TO_CONFIRM`: não foi possível confirmar, por exemplo com o registro vencido, a assinatura inválida ou o serviço indisponível.
5. **Evidências adicionais, quando habilitadas.** Para domínios, a plataforma pode consultar RDAP e DNS sobre HTTPS. Para carteiras e hashes EVM, pode consultar a rede. Em cada caso, só o domínio registrável ou o endereço público sai da plataforma.
6. **Resultado e orientação.** A interface mostra o estado, os motivos (`reason_codes`), a versão do registro, o horário e a próxima ação segura.

O registro e as evidências têm papéis distintos:

| | Registro institucional assinado | Evidências técnicas dinâmicas |
|---|---|---|
| Origem | documento assinado pela instituição, fora do servidor | consultas no momento da verificação (RDAP, DNS, leitura on-chain) |
| Papel | define o resultado | contextualiza o resultado |
| Pode mudar o estado? | sim, é a única fonte do estado | não |
| Exemplo | "este domínio está no registro" | "o domínio tem registros MX, SPF e DMARC; titular não divulgado" |

Uma evidência técnica nunca torna um canal oficial. Um titular identificado no RDAP, por exemplo, não equivale a uma confirmação da instituição.

### Análise de mensagens e identificadores

A pessoa pode colar o texto de uma mensagem recebida, com até 10 000 caracteres.

- **Extração:** a plataforma encontra até 20 identificadores no texto, como links, domínios, e-mails e telefones, e encaminha cada um ao fluxo de verificação de canais.
- **Sinais de phishing:** uma análise heurística local procura links ofuscados, nomes de marcas em domínios de terceiros e expressões típicas de engenharia social. Ela roda sem consulta à rede e não altera o estado de nenhum identificador.
- **Privacidade:** o texto não é armazenado nem registrado em log.

O resultado vale para cada identificador encontrado. A análise **não comprova a legitimidade da mensagem como um todo nem do remetente**. Uma mensagem sem identificadores reconhecíveis resulta em `UNABLE_TO_CONFIRM`.

### Inteligência de transações EVM

São três recursos distintos, com garantias diferentes.

| Recurso | O que faz | O que não faz |
|---|---|---|
| Análise estática | Decodifica a calldata colada com um catálogo fechado de funções (`transfer`, `transferFrom`, `approve`, `setApprovalForAll`) e envios de moeda nativa, e aplica 23 regras determinísticas versionadas. Mostra permissões, movimentações e a classificação de risco | Não executa a transação nem lê a rede |
| Consulta on-chain | Lê uma transação já publicada: status, bloco, confirmações, taxas e eventos `Transfer`, `Approval` e `ApprovalForAll`. Em seguida aplica a mesma análise estática | Não assina, não transmite e não simula nada na rede pública |
| Simulação EVM | Executa cenários sintéticos num serviço independente, com Anvil em `127.0.0.1:8545` e chain ID 31337. Cada execução roda sob snapshot e o estado é restaurado em seguida | Não usa rede pública nem carteira real, e o RPC do Anvil não é exposto |

A análise estática **não equivale à execução** da transação. A API principal não executa transações. A execução sintética acontece só no simulador independente, que o backend chama quando a simulação está configurada; sem ele, o pedido de simulação responde `SIMULATION_UNAVAILABLE` e a análise estática continua.

Regras que dependem de dados ausentes, como saldo anterior ou reconhecimento da contraparte, aparecem como "não avaliadas". Uma regra não avaliada nunca conta a favor da transação.

### Integridade do registro institucional

O registro institucional é um documento JSON canonicalizado (JCS, RFC 8785) e assinado com Ed25519. Antes de usá-lo, o backend confere:

- **Assinatura:** o documento foi assinado por uma chave confiável das âncoras publicadas.
- **Vigência:** o registro vale no máximo 24 horas.
- **Anti-rollback:** a sequência nunca volta para um documento mais antigo.
- **Revogação:** canais revogados deixam de ser reconhecidos.

Se qualquer conferência falhar, toda verificação responde `UNABLE_TO_CONFIRM`.

O **Offline Signer** (`signer/`) é uma ferramenta de linha de comando separada do servidor. Ele gera a chave, assina e renova o registro na estação da custodiante, sem acesso à rede, ao banco ou à aplicação. O backend recebe só o documento assinado e a chave pública. A chave privada nunca chega ao servidor, ao frontend nem ao repositório.

### Lina, a assistente explicativa

A Lina explica os resultados em linguagem simples e sugere a próxima ação segura.

- **Respostas determinísticas:** são textos revisados, escolhidos pelos `reason_codes` do resultado. Estão sempre disponíveis.
- **Respostas opcionais por IA:** dependem da Gemini API. Elas recebem só uma projeção restrita, por allowlist, do resultado já calculado, sem endereços, hashes ou valores consultados, e aparecem rotuladas como IA.
  - Sem resposta válida do provedor, a Lina volta ao catálogo revisado.
  - A Lina não decide autenticidade nem risco e não recomenda investimentos.

## Fluxos de utilização

```mermaid
flowchart TB
    subgraph canal["Verificação de canal"]
        c1["URL, domínio, e-mail, telefone,<br/>código, carteira, selo, QR Code"] --> c2["Normalização e validação"]
        c2 --> c3["Consulta ao registro assinado"]
        c3 --> c4["Estado: RECOGNIZED, NOT_RECOGNIZED<br/>ou UNABLE_TO_CONFIRM"]
        c2 -.->|quando habilitado| c5["Evidências: RDAP, DNS, leitura EVM"]
        c4 --> c6["Resultado, motivos e próxima ação"]
        c5 -.-> c6
    end
    subgraph mensagem["Análise de mensagem"]
        m1["Texto da mensagem"] --> m2["Extração de até 20 identificadores"]
        m1 --> m3["Sinais heurísticos de phishing"]
        m2 -->|cada identificador| c2
        m3 --> c6
    end
    subgraph transacao["Transação EVM"]
        t1["Calldata colada"] --> t3["Decodificação pelo catálogo fechado"]
        t2["Hash de transação publicada"] --> t4["Leitura on-chain somente leitura"]
        t4 --> t3
        t3 --> t5["Regras R-TX-001 a R-TX-023"]
        t5 --> t6["Classificação de risco e regras não avaliadas"]
        t7["Cenário sintético"] -.->|serviço opcional| t8["Simulador EVM: antes e depois"]
    end
    subgraph registro["Manutenção do registro"]
        r1["Custodiante"] --> r2["Offline Signer: assina ou renova"]
        r2 --> r3["Registro publicado com a chave pública"]
        r3 --> r4["Backend valida assinatura, vigência e sequência"]
        r4 --> c3
    end
```

## Arquitetura da solução

A aplicação principal é um monólito modular: um único serviço FastAPI serve a API e, no ambiente publicado, também o build do frontend. O simulador EVM é um serviço separado. O Offline Signer roda fora de qualquer servidor.

```mermaid
flowchart LR
    user(["Pessoa usuária"]) --> web["Frontend<br/>React + TypeScript"]
    subgraph principal["Serviço principal"]
        api["API FastAPI<br/>/api/v1"]
        trust["Trust & Verification"]
        tx["Transaction Intelligence"]
        lina["Lina"]
        api --> trust
        api --> tx
        api --> lina
    end
    subgraph simsvc["Simulador EVM, serviço opcional"]
        sim["API do simulador"] --> anvil["Anvil 127.0.0.1:8545<br/>chain ID 31337"]
    end
    web --> api
    web -.-> sim
    api --> db[("SQLite no desenvolvimento<br/>PostgreSQL no ambiente publicado")]
    trust --> registry[("Registro assinado<br/>e âncoras públicas")]
    signer["Offline Signer<br/>fora do servidor"] -.->|assina| registry
    subgraph externas["Integrações opcionais e fontes de evidências"]
        rdap["RDAP e DNS sobre HTTPS"]
        rpc["Provedores RPC EVM<br/>somente leitura"]
        sourcify["Sourcify"]
        gemini["Gemini API"]
    end
    trust -.-> rdap
    tx -.-> rpc
    tx -.-> sourcify
    lina -.-> gemini
```

Linhas contínuas são dependências do funcionamento principal. Linhas tracejadas são componentes opcionais, ligados por configuração.

- **Trust & Verification** valida o registro, verifica canais e mensagens e correlaciona as evidências.
- **Transaction Intelligence** decodifica chamadas, aplica as regras de risco e lê transações publicadas.
- **Lina** produz as explicações. As respostas por IA recebem só a projeção restrita do resultado.
- O código segue DDD, Clean Architecture e Ports & Adapters, com as regras de dependência entre camadas verificadas por testes de arquitetura. As decisões estão registradas em [ADRs](docs/architecture/decisions/).

## Tecnologias utilizadas

| Categoria | Tecnologias |
|---|---|
| Frontend | React 19, TypeScript em modo `strict`, Vite |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic Settings, ada-url (URL WHATWG e IDNA), uv |
| Persistência | SQLAlchemy 2, Alembic, SQLite (desenvolvimento), PostgreSQL com psycopg 3 (ambiente publicado, Neon) |
| Blockchain e criptografia | Ed25519 com `cryptography`, JCS (RFC 8785) próprio em `packages/trust-core`, Keccak-256 com `pycryptodome` (seletores e EIP-55), JSON-RPC somente leitura, Anvil (Foundry) e solc no simulador |
| Infraestrutura e deploy | Docker com builds em múltiplos estágios, Render (serviço principal e simulador), Vercel (frontend), Neon (PostgreSQL), GitHub Actions |
| Testes e qualidade | pytest, HTTPX, Vitest, Testing Library, jsdom, Ruff, mypy em modo `strict`, pip-audit, `npm audit`, varredura de segredos própria |

As versões exatas estão em `apps/backend/pyproject.toml`, `apps/frontend/package.json` e nos arquivos de lock.

## Disponibilidade e limitações

A coluna "Demonstração pública" resume consultas públicas feitas em 06/12/2026. Ela pode mudar com a configuração dos serviços. O padrão de cada opção está em [`.env.example`](.env.example).

| Módulo | Implementação | Demonstração pública |
|---|---|---|
| Verificação por registro assinado | Implementado | Ativo, com registro sintético renovado a cada 24 horas |
| Análise de mensagens | Implementado | Ativo |
| Evidências RDAP e DNS sobre HTTPS | Implementado; desligado por padrão (`IDENTIFICATION_EVIDENCE_ENABLED`) | Ligado (`evidence_enabled: true`); depende dos serviços externos |
| Feed de ameaças local | Implementado | Desabilitado: `THREAT_FEED_PATH` vazio e termos de uso do provedor não validados |
| Corroboração CVM/BCB | Implementado | Desabilitado (`REGULATORY_CORROBORATION_ENABLED=false`) até a validação do licenciamento ODbL |
| Análise estática de transações | Implementado | Ativo nas redes 31337, 1, 137, 56, 42161 e 8453 |
| Consulta on-chain | Implementado | Ativo nas cinco redes públicas (Ethereum, Polygon PoS, BNB Smart Chain, Arbitrum One e Base), conferido em `/api/v1/transactions/networks` em 2026-12-06 |
| ABI auxiliar do Sourcify | Implementado; desligado por padrão (`SOURCIFY_ENABLED`) | Ligado; nenhuma decodificação bem-sucedida foi observada |
| Simulador EVM | Implementado; ADR-0024 em estado `Proposed` | Publicado (9 cenários, contrato `simulation-evidence-v1`); a chamada do backend ao simulador foi validada em produção (análise `SIMULATED`). No navegador da Vercel, ainda não: `SIMULATOR_ALLOWED_ORIGINS` autoriza só a origem do Render, e o painel não carrega |
| Reconhecimento de carteiras e perfis de contrato nas regras | Implementado (`RuleSet` 1.1.0; perfis `DEMO_TOKEN_31337` e `DIVERGENT_TOKEN_31337`) | Ativo; o registro publicado não tem entradas `WALLET`, então toda contraparte aparece como não reconhecida |
| Resultado do simulador nas regras | Implementado (`RuleSet` 1.2.0, D-TX-5) | Ativo pelo backend (catálogo em 1.2.0); revisão independente do `RuleSet` pendente |
| Lina determinística | Implementado | Ativo |
| Lina com IA | Implementado; opcional, depende da Gemini API | Não validado: as consultas responderam pelo catálogo (timeout ou provedor indisponível) |
| Resposta a incidentes | Implementado; API administrativa sem autenticação | Não exposto |
| Sessões e papéis, interface em inglês e espanhol | Planejado | — |

**Limitações conhecidas:**

- **E-mail:** a análise usa o domínio e os registros DNS (MX, SPF e DMARC). A caixa postal não é sondada, e nenhuma mensagem é enviada.
- **Telefone e código de referência:** são conferidos só contra o registro assinado, sem consulta externa.
- **`NO_MATCH`:** indica só que o identificador não consta do registro consultado. Não significa domínio inválido nem fraude.
- **Leitura on-chain:** depende do provedor RPC configurado. A plataforma confere a rede e o formato das respostas, mas não o consenso da rede.
- **Instância única:** rate limit, filas e caches ficam em memória, por processo.
- **Segurança:** o projeto não passou por auditoria independente e não declara conformidade com nenhum padrão.

## Como executar

### Pré-requisitos

- Linux ou WSL 2 com `bash`
- [uv](https://docs.astral.sh/uv/) e Python 3.12
- [nvm](https://github.com/nvm-sh/nvm) com Node.js 24
- Docker, para o simulador, para os testes em PostgreSQL e para o teste da imagem

### Execução com um comando

A partir da raiz do repositório. O script instala o que faltar, gera uma chave e um registro sintéticos temporários e escuta só em `127.0.0.1`.

```bash
git clone https://github.com/luciana-pereira/verity-platform.git
cd verity-platform
bash scripts/dev-stack.sh        # backend em :8000 e Vite em :5173, com recarga automática
bash scripts/dev.sh              # build do frontend servido pelo backend, como em produção
bash scripts/dev.sh --tampered   # registro adulterado, para ver a falha segura
```

### Execução manual

Backend, em `apps/backend`. Ele precisa de um registro e de âncoras válidos; sem eles, toda verificação responde `UNABLE_TO_CONFIRM`.

```bash
uv sync --frozen
mkdir -p data
export PYTHONPATH=src:../../packages/trust-core/src
uv run --frozen alembic upgrade head
TRUST_ANCHORS_PATH=<anchors.json> REGISTRY_DOCUMENT_PATH=<registry.json> \
  uv run --frozen uvicorn verity.main:create_app --factory --host 127.0.0.1 --port 8000 --reload
```

Frontend, em `apps/frontend`, noutro terminal:

```bash
source ~/.nvm/nvm.sh && nvm use 24
npm ci
npm run dev   # http://127.0.0.1:5173, com proxy de /api para 127.0.0.1:8000
```

### Simulador EVM (opcional)

O build padrão produz o estágio final `release`, que é a imagem de execução. Em `apps/evm-simulator`:

```bash
docker build -t verity-evm-simulator .
docker run --rm -p 127.0.0.1:7860:7860 \
  -e SIMULATOR_ALLOWED_ORIGINS=http://127.0.0.1:5173,http://localhost:5173 verity-evm-simulator
```

Para usar o simulador na interface, rode o frontend com `VITE_EVM_SIMULATOR_API_URL=http://127.0.0.1:7860 npm run dev`.

### Configuração

O backend lê somente variáveis de ambiente; nenhum arquivo `.env` é carregado automaticamente.

| Variável | Finalidade |
|---|---|
| `APP_ENV` | `local-dev`, `test` ou `demo-public` |
| `DATABASE_URL` | SQLite no desenvolvimento; PostgreSQL no ambiente publicado |
| `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH` | âncoras de confiança e registro assinado |
| `IDENTIFICATION_EVIDENCE_ENABLED` | evidências RDAP e DNS no roteador de entidades |
| `EVM_RPC_*`, `EVM_RPC_ALLOWED_HOSTS` | provedores RPC da leitura on-chain |
| `VITE_EVM_SIMULATOR_API_URL` | URL do simulador, lida no build do frontend |
| `EVM_SIMULATOR_API_URL`, `EVM_SIMULATOR_TIMEOUT_SECONDS` | simulador que o backend chama quando a análise pede simulação (D-TX-5); vazia, a análise continua só estática |

A lista completa e os padrões estão em [`.env.example`](.env.example). Os guias de cada integração estão em [`docs/operations/`](docs/operations/). Segredos, como a URL do banco e as chaves de provedores, ficam no painel do provedor e nunca no repositório.

## Testes e qualidade

| Alvo | Diretório | Comandos |
|---|---|---|
| Backend e trust-core | `apps/backend` | `uv run pytest` · `uv run ruff check . ../../packages/trust-core` · `uv run mypy` |
| Backend em PostgreSQL real | raiz | `bash scripts/test-postgres.sh` |
| Offline Signer | `signer` | `uv run pytest` · `uv run ruff check .` · `uv run mypy` |
| Frontend | `apps/frontend` | `npm run typecheck` · `npm test` · `npm run build` |
| Simulador EVM, com Anvil real e sem rede | raiz | `docker build --target test -t verity-evm-simulator:test apps/evm-simulator` e `docker run --rm --network none verity-evm-simulator:test` |
| Imagem do serviço principal | raiz | `bash scripts/smoke-image.sh` |
| Segredos | raiz | `python3 scripts/scan-secrets.py` e `python3 scripts/scan-secrets.py --history` |

O workflow [`ci.yml`](.github/workflows/ci.yml) executa esses alvos. Este documento não registra resultados de execução; cada rodada é documentada com o escopo executado.

## Documentação complementar

| Tema | Documentos |
|---|---|
| Arquitetura e decisões | [blueprint](docs/architecture/blueprint.md), [C4](docs/architecture/c4.md), [mapa de contextos](docs/architecture/context-map.md), [estado atual](docs/architecture/current-state.md), [ADRs](docs/architecture/decisions/), [registro de decisões](docs/architecture/decision-register.md) |
| Operação | [execução local](docs/operations/local-development.md), [identificação de entidades](docs/operations/entity-identification.md), [redes EVM e Sourcify](docs/operations/evm-rpc.md), [renovação do registro](docs/operations/registry-renewal.md), [ETL regulatório](docs/operations/regulatory-etl.md), [Lina conversacional](docs/operations/lina-conversational.md), [resumo por IA](docs/operations/lina-ai-summary.md) |
| Implantação | [arquitetura de implantação](docs/architecture/deployment.md), [Render e Neon](docs/delivery/deploy-render.md), [checklist de release](docs/delivery/release-checklist.md), [matriz de entrega do D-10](docs/delivery/d10-completion-matrix.md) |
| Segurança e gestão de chaves | [modelo de ameaças](docs/security/threat-model.md), [controles](docs/security/security-controls.md), [gestão de chaves](docs/security/key-management.md), [Offline Signer](signer/README.md), [laboratório de segurança](lab/README.md) |
| Conformidade e licenças | [auditoria de licenças](docs/compliance/license-audit.md), [matriz ODbL CVM/BCB](docs/compliance/odbl-cvm-bcb-matrix.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |
| Simulador EVM | [operação e segurança](docs/operations/evm-simulator.md), [README do serviço](apps/evm-simulator/README.md) |
| Testes | [estratégia de testes](docs/testing/test-strategy.md) |

## Uso de IA no desenvolvimento

- **No produto:** a IA não decide autenticidade, risco ou fraude. Estados, motivos e classificações vêm de regras determinísticas. A IA aparece só nos textos opcionais da Lina, sempre rotulados.
- **Limite:** assistência de IA não substitui revisão independente.

## Licença

O código do repositório é distribuído sob a [licença MIT](LICENSE). Componentes de terceiros, como vetores de teste, dados Unicode, dependências e os arquivos originais da mascote Lina, seguem as próprias licenças e termos, descritos em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
