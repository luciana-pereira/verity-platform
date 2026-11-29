# VERITY by OneMind

VERITY propõe tornar a confiança verificável e compreensível antes de o investidor clicar, compartilhar dados ou assinar uma transação (`docs/product/product-brief.md`).

Projeto desenvolvido para um desafio de hackathon do HackLab (`docs/delivery/release-checklist.md`).

> **Estado desta branch:** fundação técnica. Existem o backend com o Shared Kernel (configuração, logs, auditoria encadeada, outbox, contadores, migração inicial), o pacote `trust-core` com JCS (RFC 8785) e os testes. Nenhum dos quatro contextos de negócio, nenhuma interface web e nenhuma verificação de canal estão implementados ainda. A maior parte de `docs/` e `specs/` descreve a arquitetura de destino.

## Sumário

- [Problema e proposta de valor](#problema-e-proposta-de-valor)
- [Público-alvo e jornadas](#público-alvo-e-jornadas)
- [O que está implementado](#o-que-está-implementado)
- [O que está planejado](#o-que-está-planejado)
- [Arquitetura e princípios técnicos](#arquitetura-e-princípios-técnicos)
- [Tecnologias e dependências](#tecnologias-e-dependências)
- [Estrutura de diretórios](#estrutura-de-diretórios)
- [Instalação local](#instalação-local)
- [Configuração de ambiente](#configuração-de-ambiente)
- [Execução do backend](#execução-do-backend)
- [Testes e verificações](#testes-e-verificações)
- [Segurança, privacidade e limitações](#segurança-privacidade-e-limitações)
- [Uso de IA no desenvolvimento](#uso-de-ia-no-desenvolvimento)
- [Licenças e terceiros](#licenças-e-terceiros)
- [Documentação](#documentação)

## Problema e proposta de valor

Investidores recebem mensagens, links e pedidos de assinatura de transação que imitam canais oficiais. A VERITY ajuda a responder três perguntas (`docs/architecture/blueprint.md` §1):

1. Este canal ou identidade consta do registro confiável?
2. O que esta chamada de transação está pedindo para eu autorizar?
3. Como a organização deve agir diante de um incidente?

A verificação prevista usa três estados (ADR-0009), sempre acompanhados de `reason_codes`, `registry_version`, `checked_at` e da próxima ação segura:

| Estado | Significado |
|---|---|
| `RECOGNIZED` | Um registro assinado, vigente, com sequência aceita e não revogado contém correspondência exata do identificador normalizado. Isso não garante a segurança de um investimento nem de toda a mensagem. |
| `NOT_RECOGNIZED` | Não há correspondência no registro consultado. Não é acusação de fraude. |
| `UNABLE_TO_CONFIRM` | Não foi possível confirmar (assinatura inválida, registro expirado, chave desconhecida, serviço indisponível etc.). |

A decisão de autenticidade e de risco será determinística; nenhum LLM participará dela (ADR-0008).

## Público-alvo e jornadas

Usuários previstos (`docs/product/product-brief.md`):

- investidor que recebe uma comunicação e quer verificar sua origem;
- operador de segurança que publica e revoga canais e responde a incidentes;
- avaliador que reproduz testes e inspeciona evidências.

Jornadas previstas, **todas planejadas**:

1. Verificar canal ou link em menos de 10 segundos.
2. Entender o que uma transação autoriza antes de assinar.
3. Responder a incidente com responsabilidades e evidências.
4. Demonstrar correção de falha em laboratório autorizado.

## O que está implementado

Tudo abaixo tem testes automatizados em `apps/backend/tests/` ou `packages/trust-core/tests/`. Na coluna "Onde", caminhos curtos são relativos a `apps/backend/src/verity/shared/`.

| Item | Situação | Onde |
|---|---|---|
| Aplicação FastAPI com `GET /api/v1/health`, que responde só `{"status": "ok"}` | Implementado | `apps/backend/src/verity/main.py` |
| Correlação por `X-Request-ID`: valor recebido aceito se tiver 8 a 64 caracteres `[A-Za-z0-9-]`; caso contrário, um UUID v4 novo | Implementado | `main.py` |
| `/docs` e `/openapi.json` desativados com `APP_ENV=demo-public` | Implementado | `main.py` |
| Configuração tipada (`APP_ENV`, `DATABASE_URL` somente `sqlite:///`, `LOG_LEVEL`); sem campo para chave privada | Implementado | `config.py` |
| Logs JSON de uma linha com `request_id` e mascaramento de campos e trechos sensíveis | Implementado | `infrastructure/logging.py` |
| Identificadores UUID v4 e relógio injetável (`ClockPort`) | Implementado | `kernel/ids.py`, `kernel/clock.py` |
| Auditoria encadeada por hash: `entry_hash = SHA-256("VERITY-AUDIT-v1\n" + JCS(registro))`, verificação da cadeia e checkpoints | Parcial: checkpoints **não são assinados** | `kernel/audit.py`, `infrastructure/audit_log.py` |
| Tabelas de auditoria somente de inserção (triggers SQLite bloqueiam `UPDATE` e `DELETE`) | Implementado | `infrastructure/db.py`, migração `0001` |
| Transactional outbox com entrega pelo menos uma vez, nova tentativa em falha e consumidor idempotente | Parcial: mecanismo pronto, ainda sem produtores nem consumidores de negócio | `infrastructure/outbox.py`, `kernel/events.py` |
| Envelope de eventos restrito aos tipos de integração do Context Map, recusando chaves sensíveis e números de ponto flutuante | Implementado | `kernel/events.py` |
| Contadores agregados com rótulos declarados por métrica e valores no formato de código em maiúsculas (sem URL, IP ou texto livre) | Parcial: rótulos previstos para contextos ainda não implementados | `kernel/metrics.py`, `infrastructure/metrics_store.py` |
| Migração Alembic inicial com as tabelas `shared_*` | Implementado | `apps/backend/migrations/` |
| JCS (RFC 8785) próprio, só com a biblioteca padrão; inteiros fora de ±(2^53 − 1) recusados | Implementado | `packages/trust-core/src/trust_core/jcs.py` |
| Vetores JCS da implementação de referência e do Apêndice B da RFC 8785, comparados byte a byte nos testes; SHA-256 dos arquivos de terceiros em `SOURCES.md`, conferível pelo comando da seção de testes | Implementado | `packages/trust-core/test-vectors/jcs/` |
| Regras de dependência DR-01 a DR-06 verificadas por testes de arquitetura (`ast`), incluindo ausência de importação de bibliotecas de rede no backend (verificação estática) e pureza do `trust-core` | Implementado | `apps/backend/tests/architecture/` |

A API atual não consulta o banco. A migração cria as tabelas usadas pelos componentes do Shared Kernel, que são exercitados pelos testes de integração.

## O que está planejado

Nada desta lista está implementado nesta branch. O detalhamento está nos documentos indicados.

- **Trust & Identity:** registro sintético assinado com Ed25519, verificação de URL, domínio, e-mail, telefone de teste, código de referência e mensagem, anti-rollback, revogação e cache (`docs/domain/trust-identity.md`, `specs/trust-verification/`, ADR-0003, ADR-0009, ADR-0010).
- **Offline Signer:** assinatura fora do processo web, na estação do custodiante (ADR-0013, `docs/security/key-management.md`).
- **Transaction Intelligence:** decodificação de chamadas EVM por catálogo fechado e simulação só em Anvil local, chain ID 31337 (`docs/domain/transaction-intelligence.md`, ADR-0005, ADR-0016).
- **Security Assurance:** registro de achados, correções e testes de regressão do laboratório. Estado: **`pending official lab`**; nenhum alvo vulnerável é criado e nenhum teste ofensivo é executado até a confirmação do laboratório oficial (ADR-0006, `specs/security-lab/`).
- **Incident Response:** incidente, linha do tempo e playbook de exercício de 30 minutos (`docs/domain/incident-response.md`, `specs/incident-response/`).
- **Administração:** sessões opacas no servidor, RBAC, aprovação dupla e separação de funções (ADR-0011, ADR-0014).
- **Frontend:** React, TypeScript `strict` e Vite, com a Lina como guia educativa determinística, nunca como selo de segurança (ADR-0007, `docs/architecture/blueprint.md` §11).
- **Operação:** rate limiting, CORS restrito, CI e Docker Compose para desenvolvimento (`docs/architecture/deployment.md`, `docs/security/security-controls.md`).

## Arquitetura e princípios técnicos

- **Modular Monolith** com quatro Bounded Contexts e Shared Kernel; sem microsserviços no MVP (ADR-0001).
- **DDD, Clean Architecture e Ports & Adapters:** `presentation → application → domain`; `infrastructure` implementa portas; o domínio não importa framework, banco nem biblioteca concreta (ADR-0002, DR-01 a DR-05 em `docs/architecture/c4.md`).
- **Isolamento do signer (planejado):** `signer/` e `apps/backend` não importam um ao outro; ambos podem usar `packages/trust-core/`, que não importa rede, banco nem framework web (DR-06).
- **SQLite no MVP**, com SQLAlchemy 2 e Alembic; PostgreSQL só como evolução (ADR-0004). Instância única.
- **Canonicalização JCS** dos payloads assinados e encadeados (ADR-0010).
- **Auditoria encadeada por hash** (ADR-0012) e **transactional outbox** para eventos críticos (ADR-0015).
- **Determinismo:** decisões de autenticidade e risco sem IA generativa (ADR-0008); a Lina só apresenta mensagens pré-aprovadas (ADR-0007).
- **Comunicação de incerteza:** erros não viram `NOT_RECOGNIZED` (ADR-0009).

Visão completa: `docs/architecture/blueprint.md`, `docs/architecture/c4.md`, `docs/architecture/context-map.md`. Decisões: `docs/architecture/decisions/` e `docs/architecture/decision-register.md`.

## Tecnologias e dependências

Versões fixadas em `apps/backend/pyproject.toml` e travadas com hashes em `apps/backend/uv.lock` (decisão Q-DEP-1).

| Uso | Pacote | Versão |
|---|---|---|
| Linguagem | Python | 3.12 |
| Gerenciador de ambiente e lock | uv | 0.13.9 (versão definida em Q-DEP-1) |
| API | FastAPI | 0.165.0 |
| Servidor ASGI | Uvicorn | 0.54.0 |
| ORM | SQLAlchemy | 2.1.9 |
| Migrações | Alembic | 1.20.1 |
| Configuração | pydantic-settings | 2.16.3 |
| Testes | pytest, HTTPX | 9.2.0, 0.28.1 |
| Lint | Ruff | 0.17.6 |
| Tipos | mypy (`strict`) | 2.4.1 |
| Auditoria de dependências | pip-audit (via `uvx`, fora do lock) | 2.10.1 |

`packages/trust-core` não tem dependências externas. Inventário completo de licenças: `THIRD_PARTY_NOTICES.md`.

## Estrutura de diretórios

Estrutura atual desta branch. A árvore de destino está em `docs/architecture/directory-tree.md`.

```text
.
├── apps/backend/
│   ├── src/verity/
│   │   ├── main.py                 # composição FastAPI, health e X-Request-ID
│   │   └── shared/
│   │       ├── config.py           # Settings tipadas
│   │       ├── kernel/             # primitivas puras: auditoria, eventos, ids, relógio, métricas
│   │       └── infrastructure/     # SQLAlchemy, auditoria, outbox, contadores, logs
│   ├── migrations/                 # Alembic (0001_shared_kernel)
│   ├── tests/                      # unit, integration, architecture
│   ├── pyproject.toml
│   └── uv.lock
├── packages/trust-core/
│   ├── src/trust_core/             # JCS (RFC 8785)
│   ├── tests/
│   └── test-vectors/jcs/           # vetores com origem e SHA-256 em SOURCES.md
├── docs/                           # produto, arquitetura, ADRs, domínio, segurança, testes, entrega
├── specs/                          # requisitos e design por contexto
├── .env.example
├── .gitattributes
├── .gitignore
├── LICENSE
├── README.md
└── THIRD_PARTY_NOTICES.md
```

## Instalação local

Pré-requisitos:

- shell POSIX; os comandos foram verificados em Linux (WSL, Ubuntu 24.04);
- [uv](https://docs.astral.sh/uv/) 0.13.9;
- Python 3.12 (`apps/backend/.python-version`).

O repositório é privado; o clone exige acesso. Até o merge da PR #1, o código está na branch `feat/fatia-1-shared-kernel`, e não na `master`.

```bash
git clone https://github.com/luciana-pereira/verity-platform.git
cd verity-platform
git switch feat/fatia-1-shared-kernel
cd apps/backend
uv sync --frozen
```

`--frozen` instala exatamente o que está em `uv.lock`, sem resolver de novo.

## Configuração de ambiente

`Settings` lê somente variáveis de ambiente; nenhum arquivo `.env` é carregado automaticamente. Variáveis desconhecidas são ignoradas.

| Variável | Valores | Padrão |
|---|---|---|
| `APP_ENV` | `local-dev`, `test`, `demo-public` | `local-dev` |
| `DATABASE_URL` | URL `sqlite:///...` (outro esquema é recusado, ADR-0004) | `sqlite:///./data/verity.db` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` |

Para usar um arquivo local, copie o exemplo para `.env` na raiz do repositório (o `.env` é ignorado pelo Git) e passe-o com `--env-file`. Em `apps/backend`:

```bash
cp ../../.env.example ../../.env
```

O backend não lê chave privada nem caminho de chave privada (ADR-0013).

## Execução do backend

Comandos executados em `apps/backend`, depois de criar o `.env` (seção anterior); sem ele, `--env-file` falha. O banco padrão fica em `./data/`, que precisa existir.

```bash
mkdir -p data
uv run --env-file ../../.env alembic upgrade head
PYTHONPATH=src:../../packages/trust-core/src \
  uv run --env-file ../../.env uvicorn verity.main:create_app --factory
```

O `PYTHONPATH` é necessário porque o backend e o `trust-core` são consumidos pelo caminho, sem empacotamento (`package = false`). Para usar só as variáveis exportadas no shell ou os padrões, remova `--env-file ../../.env` dos comandos.

Verificação:

```bash
curl -i http://127.0.0.1:8000/api/v1/health
```

Resposta esperada: `200` com `{"status":"ok"}` e o cabeçalho `X-Request-ID`. Fora de `demo-public`, a documentação OpenAPI fica em `http://127.0.0.1:8000/docs`.

## Testes e verificações

Comandos executados em `apps/backend`:

```bash
uv run pytest                                  # backend e trust-core
uv run pytest tests/architecture               # só regras de dependência
uv run ruff check . ../../packages/trust-core  # lint
uv run mypy                                    # tipos, modo strict
uv lock --check                                # lock coerente com pyproject.toml
uv export --frozen --format requirements-txt --no-emit-project -o /tmp/verity-requirements.txt
uvx --from pip-audit==2.10.1 pip-audit --strict --require-hashes --disable-pip \
  -r /tmp/verity-requirements.txt               # vulnerabilidades conhecidas
```

Integridade dos vetores JCS de terceiros, a partir da raiz do repositório:

~~~bash
cd packages/trust-core/test-vectors/jcs/rfc8785-cyberphone
grep -E '^[0-9a-f]{64}  ' ../SOURCES.md | sha256sum -c
~~~

Os testes de integração usam um SQLite temporário por teste; nenhum banco é criado no repositório. Na revisão desta branch, `uv run pytest` reportou 138 testes aprovados e as demais verificações terminaram sem erros.

Estratégia de testes: `docs/testing/test-strategy.md`.

## Segurança, privacidade e limitações

Este projeto é um MVP de Hackathon. **Não passou por auditoria de segurança independente e não declara conformidade com nenhum padrão.** Os controles previstos e seus estados estão em `docs/security/security-controls.md`; o modelo de ameaças está em `docs/security/threat-model.md`.

Medidas presentes nesta branch:

- segredos fora do Git: `.env`, chaves e bancos locais estão no `.gitignore`; `.env.example` só tem valores não secretos;
- logs com mascaramento de campos sensíveis (tokens, senhas, cookies, texto de mensagem, calldata);
- eventos de integração recusam chaves sensíveis no payload;
- contadores sem dados individuais;
- `/api/v1/health` sem versão, ambiente ou detalhes internos;
- dependências fixadas com hashes e verificáveis com pip-audit (execução manual; não há CI).

Limitações conhecidas:

- não há autenticação, autorização, rate limiting, CORS configurado nem CI;
- checkpoints da auditoria não são assinados; a cadeia detecta alteração e truncamento até o último checkpoint conhecido, mas registros posteriores podem ser removidos sem detecção (ADR-0012);
- os triggers de somente inserção bloqueiam `UPDATE` e `DELETE` comuns, mas não impedem quem pode remover os triggers ou acessar diretamente o arquivo do banco;
- SQLite e instância única; não há escala horizontal (ADR-0004);
- o laboratório de segurança está **`pending official lab`** (ADR-0006);
- todos os dados previstos para a demonstração são sintéticos; não há integração com sistemas reais da Glina ou de terceiros.

## Uso de IA no desenvolvimento

- O código, os testes e parte da documentação desta branch foram produzidos com assistência de IA. Ferramenta registrada no desenvolvimento desta branch: Kiro (assistente de código).
- As decisões técnicas foram aprovadas pela responsável pelo repositório e estão registradas em `docs/architecture/decision-register.md`.
- Parte dos documentos em `docs/` e `specs/` tem origem em um pacote Blueprint incorporado ao repositório; os demais foram criados ou alterados depois, com assistência de IA. **A autoria e a procedência desse pacote ainda não foram confirmadas**, e nenhuma autoria individual é atribuída a ele aqui.
- O produto não usa IA para decidir autenticidade, risco ou fraude (ADR-0008).

## Licenças e terceiros

- Código do repositório: MIT (`LICENSE`).
- Vetores JCS de `packages/trust-core/test-vectors/jcs/rfc8785-cyberphone/`: Apache License 2.0, Copyright 2018 Anders Rundgren, sem modificação; não são relicenciados como MIT (`packages/trust-core/test-vectors/jcs/SOURCES.md`).
- Tabela do Apêndice B da RFC 8785 transcrita com citação.
- Dependências Python: licenças permissivas, exceto MPL-2.0 (copyleft fraco, por arquivo) em `certifi` e `pathspec`, usadas só em desenvolvimento; inventário em `THIRD_PARTY_NOTICES.md`.
- Imagens da mascote Lina não estão incluídas; quando forem, seguirão o kit oficial e o edital do evento.

## Documentação

| Tema | Documento |
|---|---|
| Produto | `docs/product/product-brief.md` |
| Arquitetura | `docs/architecture/blueprint.md`, `c4.md`, `context-map.md`, `data-model.md`, `sequences.md`, `deployment.md`, `quality-attributes.md` |
| Decisões | `docs/architecture/decisions/` (ADR-0001 a ADR-0017), `docs/architecture/decision-register.md` |
| Domínio | `docs/domain/` |
| Segurança | `docs/security/security-controls.md`, `threat-model.md`, `key-management.md` |
| Testes | `docs/testing/test-strategy.md` |
| Entrega | `docs/delivery/release-checklist.md` |
| Specs | `specs/trust-verification/`, `specs/transaction-intelligence/`, `specs/security-lab/`, `specs/incident-response/` |
