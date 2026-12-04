<p align="center">
  <img src="docs/assets/verity-banner.svg" alt="VERITY by OneMind: confiança verificável antes do clique, do compartilhamento e da assinatura" width="100%">
</p>


<p align="center">
  <strong>Verificação de canais por registro assinado</strong> ·
  <strong>Análise de transações em português</strong> ·
  <strong>Resposta a incidentes</strong> ·
  <strong>Lina, a assistente educativa</strong>
</p>

| | |
|---|---|
| **Demo pública** | Backend(Render): https://verity-vxp8.onrender.com/ </br> Frontend(Vercel): https://verity-platform-two.vercel.app/  |
| **Stack** | Python 3.12, FastAPI, SQLAlchemy 2 e Alembic · React 19, TypeScript `strict` e Vite · SQLite (local) e PostgreSQL (Neon) |
| **Arquitetura** | Modular Monolith com DDD, Clean Architecture e Ports & Adapters (ADR-0001, ADR-0002) |
| **Executar localmente** | `bash scripts/dev-stack.sh` ([Início rápido](#início-rápido)) |
| **Licença** | [`LICENSE`](LICENSE) e [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) |

VERITY propõe tornar a confiança verificável e compreensível antes de o investidor clicar, compartilhar dados ou assinar uma transação (`docs/product/product-brief.md`).

## Sumário

- [Início rápido](#início-rápido)
- [Fluxo da aplicação](#fluxo-da-aplicação)
- [Avaliação do D-10](#avaliação-do-d-10)
- [Problema e proposta de valor](#problema-e-proposta-de-valor)
- [Público-alvo e jornadas](#público-alvo-e-jornadas)
- [O que está implementado](#o-que-está-implementado)
- [O que está planejado](#o-que-está-planejado)
- [Arquitetura e princípios técnicos](#arquitetura-e-princípios-técnicos)
- [Tecnologias e dependências](#tecnologias-e-dependências)
- [Estrutura de diretórios](#estrutura-de-diretórios)
- [Instalação local](#instalação-local)
- [Configuração de ambiente](#configuração-de-ambiente)
- [Execução com um comando](#execução-com-um-comando)
- [Frontend: build e execução manual](#frontend-build-e-execução-manual)
- [Publicação: Render + Neon](#publicação-render--neon)
- [Execução do backend](#execução-do-backend)
- [Testes e verificações](#testes-e-verificações)
- [Segurança, privacidade e limitações](#segurança-privacidade-e-limitações)
- [Uso de IA no desenvolvimento](#uso-de-ia-no-desenvolvimento)
- [Licenças e terceiros](#licenças-e-terceiros)
- [Documentação](#documentação)

## Início rápido

Pré-requisitos: Linux ou WSL 2 com `bash`, [uv](https://docs.astral.sh/uv/) e [nvm](https://github.com/nvm-sh/nvm) com Node.js 24. Detalhes em [Instalação local](#instalação-local).

```bash
git clone https://github.com/luciana-pereira/verity-platform.git
cd verity-platform
bash scripts/dev-stack.sh
```

O comando instala o que faltar, gera um registro sintético assinado e sobe **frontend e backend juntos**, com recarga automática:

| Serviço | Endereço |
|---|---|
| Interface (Vite) | http://127.0.0.1:5173 |
| API (FastAPI) | http://127.0.0.1:8000/api/v1/health |

**Ctrl+C** encerra os dois e apaga os arquivos temporários. Para ver o build servido pela própria API, como em produção, use `bash scripts/dev.sh`.

O guia completo, com portas, execução manual e solução de problemas, está em [`docs/operations/local-development.md`](docs/operations/local-development.md).

## Fluxo da aplicação

Os diagramas mostram o que está implementado. As integrações externas marcadas como opcionais vêm **desligadas por padrão**.

### Visão geral dos componentes

```mermaid
flowchart TB
    user([Pessoa investidora ou equipe da instituição]) --> web
    subgraph app["VERITY: um serviço FastAPI, mesma origem"]
        web["Interface web<br/>React + TypeScript"]
        api["API /api/v1"]
        trust["Trust & Identity<br/>verificação, mensagem, roteador de entidades"]
        tx["Transaction Intelligence<br/>análise estática e leitura on-chain"]
        ir["Incident Response<br/>incidentes e timeline"]
        lina["Lina<br/>catálogo determinístico e conversa opcional"]
        web --> api
        api --> trust & tx & ir & lina
    end
    trust --> registry[("Registro assinado Ed25519<br/>deploy/registry")]
    trust & ir --> db[("SQLite local<br/>PostgreSQL no Neon")]
    signer["Offline Signer<br/>fora do servidor"] -. assina .-> registry
    subgraph ext["Fontes externas opcionais, só leitura"]
        rpc["RPC EVM em allowlist"]
        sourcify["Sourcify"]
        rdap["RDAP e DNS sobre HTTPS"]
        gemini["Gemini API"]
    end
    tx -.-> rpc & sourcify
    trust -.-> rdap
    lina -.-> gemini
```

### Verificação de um canal

```mermaid
sequenceDiagram
    actor P as Pessoa
    participant UI as Interface
    participant API as POST /api/v1/verifications
    participant N as Normalização (ADR-0010)
    participant R as Registro assinado
    participant L as Lina
    P->>UI: informa site, domínio, e-mail, telefone ou código
    UI->>API: input_type + value
    API->>N: normaliza (WHATWG URL, IDNA, E.164)
    N-->>API: valor normalizado ou motivo de recusa
    API->>R: assinatura, vigência, anti-rollback e revogação
    alt registro válido
        R-->>API: correspondência exata de tipo e valor
        API-->>UI: RECOGNIZED ou NOT_RECOGNIZED + reason_codes
    else registro vencido, inválido ou indisponível
        API-->>UI: UNABLE_TO_CONFIRM + motivo
    end
    UI->>L: estado e reason_codes
    L-->>P: explicação determinística e próxima ação segura
```

### Roteador Unificado de Entidades

```mermaid
flowchart LR
    input["10 tipos de entrada<br/>link, domínio, e-mail, telefone, código,<br/>mensagem, carteira ou transação, QR, selo, sessão"]
    --> extract["Extração pura<br/>entidades tipadas"]
    extract --> verdict["Veredito local no registro assinado<br/>RECOGNIZED / NOT_RECOGNIZED / UNABLE_TO_CONFIRM"]
    extract --> local["Avaliação local<br/>Pix EMV + CRC16, selo Ed25519,<br/>telefone, códigos"]
    extract -->|"só domínio registrável<br/>e endereço ou hash EVM"| evidence["Evidências opcionais<br/>RDAP, DNS, feed local, RPC, Sourcify,<br/>base CVM/BCB"]
    evidence --> correlate["CorrelationRuleSet v1<br/>identificação, corroboração, sinais"]
    verdict & local & correlate --> response["Resposta com o veredito separado<br/>do bloco identification"]
```

### Análise de transação

```mermaid
flowchart LR
    tx["Chamada colada<br/>ou hash de transação"] --> decode["Decodificação pelo<br/>catálogo fechado"]
    tx -->|hash| read["Leitura on-chain somente leitura<br/>RPC em allowlist, redes habilitadas"]
    read --> decode
    decode --> rules["RuleSet determinístico<br/>R-TX-001 a R-TX-023"]
    rules --> risk["BAIXO, ATENÇÃO ou PERIGO<br/>com regras acionadas e não avaliadas"]
    read -.-> abi["ABI auxiliar do Sourcify<br/>nunca prova de legitimidade"]
```

### Lina conversacional

```mermaid
sequenceDiagram
    actor P as Pessoa
    participant C as Chat da Lina
    participant S as Backend
    participant G as Gemini (opcional)
    P->>C: pergunta, com ou sem a análise atual
    C->>S: mensagem + conversation_id + analysis_context_id
    S->>S: recusa pedidos de decisão, remove dados pessoais
    alt IA ligada e disponível
        S->>G: instrução fixa + contexto autorizado + histórico curto
        G-->>S: resposta JSON
        S->>S: valida a saída
        S-->>C: resposta marcada como gerada por IA
    else IA desligada ou indisponível
        S-->>C: resposta do catálogo revisado, com aviso
    end
```

Mais diagramas, como o C4 e o mapa de contextos, estão em `docs/architecture/c4.md`, `docs/architecture/context-map.md` e `docs/architecture/sequences.md`.

## Avaliação do D-10



| Entregável | Onde | Evidência | Situação |
|---|---|---|---|
| Verificador "isto é oficial?" contra registro assinado | tela Verificação; `POST /api/v1/verifications` e `/verifications/message` | Testes locais; registro sequência 3 publicado; falha segura vista em produção com o registro vencido | Comprovado localmente; resposta "reconhecido" na demo ainda sem registro |
| Monitor do registro (assinatura, validade, sequência, alerta com 6 h de antecedência) | `.github/workflows/registry-monitor.yml`, `scripts/check-registry.py` | Testes e execução local (sequência 3 `VALID`) | Sem evidência pública do Actions |
| Analisador de phishing (heurístico, sem novo estado) | campo `analysis` da verificação de mensagem | Testes locais; falsos positivos e negativos não medidos | Comprovado localmente |
| Decodificador de transações em português | tela Transações; `POST /api/v1/transactions/analyses` | Testes locais; catálogo publicado | Comprovado localmente. Análise estática em 31337 e nas cinco redes da D3; consulta somente leitura de transações publicadas (testada com RPC simulado e Anvil, sem provedor configurado em produção) |
| Laboratório isolado e relatório de falhas | `lab/`, `lab/findings/`, `.github/workflows/security-lab.yml` | Reprodução local de LAB-001 e LAB-002 (13 de 13) | Sem evidência pública do Actions; o laboratório não faz parte da demo |
| Correções com testes automatizados | `docs/security/d10-lab-test-matrix.md` | Regressões locais aprovadas | **Parcial:** as defesas da VERITY já existiam (prevenção, não correção); a prova "falha antes, passa depois" usou scripts fora do repositório |
| Defesas de base (rate limit, validação de entrada, segredos fora do código) | `shared/infrastructure/http_security.py`, `rate_limit.py`, `scripts/scan-secrets.py` | Testes locais; varredura da árvore atual sem achado; validação de entrada vista em produção | Comprovado localmente; rate limit por processo (instância única) |

Detalhe por requisito: `docs/delivery/d10-completion-matrix.md`. Validação em produção: `docs/delivery/prd-validation-checklist.md`. Licenças: `docs/compliance/license-audit.md` (LGPL autorizada pela organização em 03/12/2026; ODbL em aberto).

## Problema e proposta de valor

Investidores recebem mensagens, links e pedidos de assinatura de transação que imitam canais oficiais. A VERITY ajuda a responder três perguntas (`docs/architecture/blueprint.md` §1):

1. Este canal ou identidade consta do registro confiável?
2. O que esta chamada de transação está pedindo para eu autorizar?
3. Como a organização deve agir diante de um incidente?

A verificação usa três estados (ADR-0009), sempre acompanhados de `reason_codes`, `registry_version`, `checked_at` e da próxima ação segura:

| Estado | Significado |
|---|---|
| `RECOGNIZED` | Um registro assinado, vigente, com sequência aceita e não revogado contém correspondência exata do identificador normalizado. Isso não garante a segurança de um investimento nem de toda a mensagem. |
| `NOT_RECOGNIZED` | Não há correspondência no registro consultado. Não é acusação de fraude. |
| `UNABLE_TO_CONFIRM` | Não foi possível confirmar (assinatura inválida, registro expirado, chave desconhecida, serviço indisponível etc.). |

A decisão é determinística; nenhum LLM participa dela (ADR-0008).

## Público-alvo e jornadas

Usuários previstos (`docs/product/product-brief.md`):

- investidor que recebe uma comunicação e quer verificar sua origem;
- operador de segurança que publica e revoga canais e responde a incidentes;
- avaliador que reproduz testes e inspeciona evidências.

Jornadas previstas:

1. Verificar canal ou link em menos de 10 segundos. **Parcial:** a API e a interface web de verificação existem; a meta de tempo não foi medida.
2. Entender o que uma transação autoriza antes de assinar. **Parcial:** análise estática de transações EVM sintéticas (rede local, chain ID 31337) por API e tela; sem simulação, sem perfis de contrato e sem reconhecimento de contrapartes.
3. Responder a incidente com responsabilidades e evidências. **Parcial:** registro, listagem, mudança de status (`CLOSED` é terminal) e timeline de incidentes (API administrativa sem autenticação, desligada por padrão, e tela; `docs/architecture/incident-response.md`); sem papéis, playbook, evidências nem revogação.
4. Demonstrar correção de falha em laboratório montado pela própria equipe (Edital nº 01/2026, Versão 2, item 4.5). **Parcial:** dois achados no OWASP Juice Shop isolado e correção com teste de regressão; a prova "falha antes, passa depois" ainda precisa ser reproduzida a partir do repositório (`docs/delivery/d10-completion-matrix.md`).

## O que está implementado

Tudo abaixo tem testes automatizados em `apps/backend/tests/`, `packages/trust-core/tests/`, `signer/tests/` ou `apps/frontend/src/test/`. Detalhes por módulo: `docs/architecture/current-state.md`.

### Trust & Identity

Caminhos curtos relativos a `apps/backend/src/verity/trust/`.

| Item | Situação | Onde |
|---|---|---|
| `POST /api/v1/verifications` para `URL_ORIGIN`, `DOMAIN`, `EMAIL`, `PHONE_TEST` e `INSTITUTION_REFERENCE_CODE`, com `state`, `reason_codes`, `registry_version`, `checked_at` e `next_safe_action` | Implementado | `presentation/api.py`, `application/` |
| `POST /api/v1/verifications/message`: extrai até 20 identificadores de um texto de até 10 000 caracteres e verifica cada um; o texto não é persistido nem registrado em log | Implementado | `domain/`, `application/` |
| `GET /api/v1/registry/current` e `GET /api/v1/registry/trust-anchors` (503 quando indisponível) | Implementado | `presentation/api.py` |
| Validação do documento de registro: assinatura Ed25519, schema v1, vigência, chave confiável, revogação, anti-rollback por marca d'água | Implementado | `domain/`, `infrastructure/` |
| Normalização (WHATWG URL e IDNA via `ada-url`; host IP recusado) | Implementado | `infrastructure/`, ADR-0010 |
| Sinais `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` (UTS #39, dados Unicode 15.0.0); nunca mudam o estado | Implementado | `infrastructure/unicode_security.py` |
| `WALLET` | Não suportado: retorna `INPUT_TYPE_NOT_SUPPORTED` | `domain/model.py` |
| Registro, âncoras e documento | Parcial: lidos de arquivos somente leitura (`TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH`); sem publicação nem aprovação dupla | `infrastructure/` |

### Offline Signer

Caminhos relativos a `signer/`. Ferramenta local, sem rede, banco nem servidor, com ambiente próprio (ADR-0013, DR-06).

| Item | Situação | Onde |
|---|---|---|
| `keygen`: par Ed25519; chave privada PKCS#8 PEM cifrada com senha, permissão `0600`, sem sobrescrever | Implementado | `src/verity_signer/keys.py` |
| `sign`: valida schema v1, vigência (até 24 h, `not_before` recente), `key_id` e documento anterior; mostra resumo e exige confirmação; grava registro local de assinaturas sem segredos | Implementado | `src/verity_signer/registry.py`, `cli.py` |
| `verify`: confere a assinatura com a chave pública | Implementado | `cli.py` |
| Demonstração ponta a ponta com o backend (assinatura válida e adulterada) | Implementado | `scripts/demo-offline-signer.sh` |
| Perfis de declaração de chave e de checkpoint de auditoria, rotação, pedido de assinatura preparado pelo backend | Não implementado | — |

### Frontend web

Caminhos relativos a `apps/frontend/src/`. React, TypeScript `strict` e Vite (D-FE-1); consome só os endpoints acima.

| Item | Situação | Onde |
|---|---|---|
| Verificação de mensagem (`/verifications/message`), com código de referência opcional (`/verifications` com `INSTITUTION_REFERENCE_CODE`) | Implementado | `App.tsx`, `api.ts` |
| Verificação de canal (site, domínio, e-mail, telefone de teste, código de referência) | Implementado | `App.tsx`, `api.ts` |
| Cartão de resultado com o estado recebido da API, motivos, versão do registro, horário, próxima ação segura e canais vinculados ao código | Implementado | `components/ResultCard.tsx`, `content.ts` |
| Avisos de endereço parecido (`LOOKALIKE_SUSPECTED`) e de alfabetos misturados (`MIXED_SCRIPT`) | Implementado | `components/ResultCard.tsx` |
| Indisponibilidade: erro de rede, 5xx ou resposta inválida viram "Não foi possível confirmar", nunca estado positivo | Implementado | `api.ts` |
| Situação do registro assinado (vigente ou indisponível), via `GET /api/v1/registry/current` | Implementado | `App.tsx` |
| Temas Claro, Escuro e Alto contraste (escolha salva, preferência do sistema ou `?theme=`) | Implementado | `theme.ts`, `styles.css` |
| Lina com os 10 arquivos originais do kit do Hacklab, sem edição, pose escolhida pelo contexto (D-FE-3) | Implementado | `components/Lina.tsx`, `linaContext.ts`, `assets/lina/` |
| Build servido pelo FastAPI na mesma origem da API; proxy `/api` do Vite em desenvolvimento (D-FE-2) | Implementado | `apps/backend/src/verity/main.py`, `apps/frontend/vite.config.ts` |
| Tela "Analisar transação": exemplos sintéticos, explicação da chamada, regras acionadas, não avaliadas e limites; falas da Lina por `reason_codes` | Implementado (análise estática) | `features/transaction-intelligence/` |
| Tela "Resposta a incidentes" (painel, lista com filtros, detalhes, timeline, criação e mudança de status) | Implementado (a API que ela consome não tem autenticação e vem desligada) | `features/incident-response/` |
| Textos em inglês e espanhol | Não implementado | — |

### Incident Response
Caminhos relativos a `apps/backend/src/verity/incident_response/`. Detalhes, endpoints e limites em `docs/architecture/incident-response.md`.
| Item | Situação | Onde |
|---|---|---|
| `POST/GET /api/v1/admin/incidents`, `GET /api/v1/admin/incidents/{id}`, `GET /api/v1/admin/incidents/summary`, `POST /api/v1/admin/incidents/{id}/transitions` e `GET /api/v1/admin/incidents/{id}/timeline`, com paginação, filtros e busca. **Sem autenticação**: só é montada com `INCIDENT_ADMIN_API_ENABLED=true` e a aplicação recusa subir com isso em `demo-public` | Implementado (não validado) | `presentation/api.py` |
| Ciclo de status `OPEN`, `INVESTIGATING`, `CONTAINMENT`, `RESOLVED`, `CLOSED`, sem reabertura (`CLOSED` é terminal), e controle otimista de versão | Implementado | `domain/model.py`, `application/` |
| Persistência SQLite e PostgreSQL, timeline somente inserção (triggers), auditoria encadeada e outbox (`IncidentDeclared`, `IncidentClosed`, com `aggregate_version`) na mesma transação | Implementado (não validado) | `infrastructure/` |
| `CLOSED` terminal: sem reabertura, também no banco (trigger); nova ocorrência exige novo incidente | Implementado (ADR-0019 aceito em 2026-12-04) | `domain/model.py`, migration `0004` |
| `related_incident_id`: referência opcional e imutável da nova ocorrência a um incidente anterior já `CLOSED`, sem alterá-lo; fora dos eventos de integração | Implementado (não validado; testes de API, repositório e banco passam em SQLite e PostgreSQL) | `domain/model.py`, `application/commands.py`, migration `0007` |
| Resultado do encerramento (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`) e `closure_outcome` em `IncidentClosed` | Não implementado: vocabulário aprovado (ADR-0019), mas o domínio ainda não determina o resultado | — |
| Projeção `trust_active_incidents` em Trust, consumidor idempotente e atômico (`process_once`), regra de versão, reconstrução; despachante da outbox opt-in (`OUTBOX_DISPATCHER_ENABLED`), que recusa evento sem handler | Implementado (não validado) | `apps/backend/src/verity/trust/`, `shared/infrastructure/outbox.py` |
| Autenticação, papéis, aprovação e revogação via Trust | Não implementado: as rotas são públicas, com rate limit nas escritas | — |
| Playbook, ações, evidências, comunicações e encerramento com critérios | Não implementado | — |

### Shared Kernel e trust-core

Na coluna "Onde", caminhos curtos são relativos a `apps/backend/src/verity/shared/`.

| Item | Situação | Onde |
|---|---|---|
| Aplicação FastAPI com `GET /api/v1/health`, que responde só `{"status": "ok"}` | Implementado | `apps/backend/src/verity/main.py` |
| Correlação por `X-Request-ID`: valor recebido aceito se tiver 8 a 64 caracteres `[A-Za-z0-9-]`; caso contrário, um UUID v4 novo | Implementado | `main.py` |
| `/docs` e `/openapi.json` desativados com `APP_ENV=demo-public` | Implementado | `main.py` |
| Configuração tipada (ver [Configuração de ambiente](#configuração-de-ambiente)); sem campo para chave privada | Implementado | `config.py` |
| Logs JSON de uma linha com `request_id` e mascaramento de campos e trechos sensíveis | Implementado | `infrastructure/logging.py` |
| Identificadores UUID v4 e relógio injetável (`ClockPort`) | Implementado | `kernel/ids.py`, `kernel/clock.py` |
| Auditoria encadeada por hash: `entry_hash = SHA-256("VERITY-AUDIT-v1\n" + JCS(registro))`, verificação da cadeia e checkpoints | Parcial: checkpoints **não são assinados** | `kernel/audit.py`, `infrastructure/audit_log.py` |
| Tabelas de auditoria somente de inserção (triggers em SQLite e em PostgreSQL bloqueiam `UPDATE` e `DELETE`; no PostgreSQL, também `TRUNCATE`) | Implementado | `infrastructure/db.py`, migração `0001` |
| Transactional outbox com entrega pelo menos uma vez, nova tentativa em falha e consumidor idempotente | Parcial: Trust produz `RollbackDetected`; ainda não há consumidores | `infrastructure/outbox.py`, `kernel/events.py` |
| Envelope de eventos restrito aos tipos de integração do Context Map, recusando chaves sensíveis e números de ponto flutuante | Implementado | `kernel/events.py` |
| Contadores agregados com rótulos declarados por métrica e valores no formato de código em maiúsculas (sem URL, IP ou texto livre) | Implementado para `verification_completed`; `transaction_analyzed` é só previsto | `kernel/metrics.py`, `infrastructure/metrics_store.py` |
| Migrações Alembic `0001_shared_kernel` (tabelas `shared_*`), `0002_trust_watermarks`, `0003_incident_response` (tabelas `ir_*`), `0004_incident_closed_terminal`, `0005_trust_active_incidents`, `0006_regulatory_registry` e `0007_incident_related_ref` | Implementado (não aplicadas nesta entrega) | `apps/backend/migrations/` |
| JCS (RFC 8785) próprio, só com a biblioteca padrão; inteiros fora de ±(2^53 − 1) recusados | Implementado | `packages/trust-core/src/trust_core/jcs.py` |
| Envelope do documento assinado (`key_id`, `document_hash`, base64url) e verificação Ed25519 via `cryptography`, sem operação com chave privada | Implementado | `packages/trust-core/src/trust_core/envelope.py`, `ed25519.py` |
| Vetores JCS da implementação de referência e do Apêndice B da RFC 8785, comparados byte a byte nos testes; SHA-256 dos arquivos de terceiros em `SOURCES.md`, conferível pelo comando da seção de testes | Implementado | `packages/trust-core/test-vectors/jcs/` |
| Regras de dependência DR-01 a DR-06 verificadas por testes de arquitetura (`ast`), incluindo ausência de importação de bibliotecas de rede no backend (verificação estática) e pureza do `trust-core` | Implementado | `apps/backend/tests/architecture/` |
| Banco: SQLite no desenvolvimento e PostgreSQL no ambiente publicado, mesmas migrations; migrations sob lock consultivo no PostgreSQL (ADR-0018) | Implementado e testado em PostgreSQL 17 real | `infrastructure/db.py`, `migrations/env.py`, `tests/integration/test_postgres.py` |
| Banco indisponível: sem registro validado em cache, o registro passa a indisponível (503) e a verificação responde `UNABLE_TO_CONFIRM`; com o registro em cache, segue valendo até 5 minutos | Implementado | `trust/infrastructure/sql_trust_state.py`, `tests/integration/test_database_failure.py` |
| Rate limit de 30 verificações por minuto por cliente nas duas rotas públicas, com `429` e `Retry-After`; cliente identificado pelo cabeçalho da borda (`CF-Connecting-IP` no Render) ou, na falta dele, por proxy confiável, sem aceitar `X-Forwarded-For` forjado (D-HTTP-2) | Implementado; o contador é local ao processo (instância única) | `infrastructure/rate_limit.py`, `infrastructure/http_security.py` |
| Transaction Intelligence: `POST /api/v1/transactions/analyses` e `GET /api/v1/transactions/catalog`; validação com EIP-55 (Keccak-256), catálogo v1.0.0 (quatro funções) e `RuleSet` v1.0.0 (23 regras, sempre todas na resposta); sem nível "seguro"; um pedido de simulação responde `SIMULATION_UNAVAILABLE` | Implementado (só análise estática; sem simulador, sem perfis de contrato e sem reconhecimento de carteiras) | `apps/backend/src/verity/transaction_intelligence/` |
| Limite de corpo (128 KiB, `413`), erro `500` genérico sem detalhes internos e cabeçalhos de segurança também nas respostas JSON (HSTS só em `demo-public`) | Implementado | `infrastructure/http_security.py`, `tests/integration/test_http_hardening.py` |
| Procedimento para criar e renovar o registro assinado da demonstração, com a chave fora do repositório e do servidor | Implementado e testado; o primeiro registro precisa ser criado pela custodiante | `scripts/renew-registry.sh`, `deploy/registry/` |
| Imagem Docker, Blueprint do Render e teste de fumaça com PostgreSQL real | Implementado e testado localmente; publicado no Render (https://verity-vxp8.onrender.com) | `Dockerfile`, `render.yaml`, `scripts/smoke-image.sh` |
| CI no GitHub Actions e varredura de segredos (árvore e histórico) | Parcial: workflow validado com `actionlint`, ainda **não executado** no GitHub; a varredura roda localmente | `.github/workflows/ci.yml`, `scripts/scan-secrets.py` |

O banco guarda auditoria, outbox, contadores e a marca d'água anti-rollback; o registro e as âncoras vêm de arquivos.


## Arquitetura e princípios técnicos

O VERITY segue os ADRs aceitos em `docs/architecture/decisions/`. Parte dos princípios abaixo é verificada por testes de arquitetura (`apps/backend/tests/architecture/`), e as decisões que aprovei estão registradas em `docs/architecture/decision-register.md`.

- **Modular Monolith** com quatro Bounded Contexts e Shared Kernel; sem microsserviços no MVP (ADR-0001).
- **DDD, Clean Architecture e Ports & Adapters:** `presentation → application → domain`; `infrastructure` implementa portas; o domínio não importa framework, banco nem biblioteca concreta (ADR-0002, DR-01 a DR-05 em `docs/architecture/c4.md`).
- **Isolamento do signer:** `signer/` e `apps/backend` não importam um ao outro (verificado por teste de arquitetura); ambos podem usar `packages/trust-core/`, que não importa rede, banco nem framework web (DR-06).
- **SQLite no desenvolvimento e PostgreSQL no ambiente publicado**, com SQLAlchemy 2 e Alembic (ADR-0004, ADR-0018). Instância única.
- **Topologia da publicação (D-DEPLOY-2):** um único serviço Docker no Render serve o frontend e a API na mesma origem; o banco é um PostgreSQL gerenciado no Neon, acessado pela URL Direct com TLS. O Render não provisiona banco. As migrations rodam no início de cada deploy, protegidas por `pg_advisory_lock` de sessão.

```text
navegador ──HTTPS──> Render: serviço web "verity" (Docker, uma instância)
                       ├─ FastAPI: /api/v1/... e o build do frontend (mesma origem)
                       ├─ deploy/registry/: registro assinado e âncoras (só chave pública)
                       └─ entrypoint: alembic upgrade head ─┐
                                                            └─TLS──> Neon: PostgreSQL (URL Direct)
estação da custodiante: Offline Signer + chave privada (nunca no Render nem no Git)
```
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
| Driver PostgreSQL (ADR-0018) | psycopg[binary] | 3.3.9 |
| Ed25519 (só verificação, Q-DEP-3) | cryptography | 50.0.2 |
| URL WHATWG e IDNA UTS #46 (Q-DEP-4) | ada-url | 4.1.1 |
| Testes | pytest, HTTPX | 9.2.0, 0.28.1 |
| Lint | Ruff | 0.17.6 |
| Tipos | mypy (`strict`) | 2.4.1 |
| Auditoria de dependências | pip-audit (via `uvx`, fora do lock) | 2.10.1 |

`packages/trust-core` depende só de `cryptography`. Dados Unicode 15.0.0 versionados (D-2B-3), sem dependência Python. Inventário completo de licenças: `THIRD_PARTY_NOTICES.md`.

Frontend (`apps/frontend/`, D-FE-1), versões exatas em `package.json` e travadas com integridade em `package-lock.json`:

| Uso | Pacote | Versão |
|---|---|---|
| Runtime | Node.js | 24 (`engines`: `>=24 <25`), com nvm |
| Interface | React, React DOM | 19.3.1 |
| Linguagem | TypeScript (`strict`) | 7.0.2 |
| Build e servidor de desenvolvimento | Vite, `@vitejs/plugin-react` | 8.3.8, 6.3.0 |
| Testes | Vitest, Testing Library (React), jsdom | 5.1.1, 16.3.3, 31.0.1 |

## Estrutura de diretórios

Estrutura atual desta branch. A árvore de destino está em `docs/architecture/directory-tree.md`.

```text
.
├── apps/backend/
│   ├── src/verity/
│   │   ├── main.py                 # composição FastAPI, health e X-Request-ID
│   │   ├── shared/
│   │   │   ├── config.py           # Settings tipadas
│   │   │   ├── kernel/             # primitivas puras: auditoria, eventos, ids, relógio, métricas
│   │   │   └── infrastructure/     # SQLAlchemy, auditoria, outbox, contadores, logs
│   │   └── trust/                  # Trust & Identity: domain, application, infrastructure, presentation
│   ├── migrations/                 # Alembic (0001 a 0005)
│   ├── tests/                      # unit, integration, architecture, vectors (WPT)
│   ├── pyproject.toml
│   └── uv.lock
├── packages/trust-core/
│   ├── src/trust_core/             # JCS (RFC 8785), envelope, verificação Ed25519
│   ├── tests/
│   └── test-vectors/               # jcs/, ed25519/, registry/v1/ (origem e SHA-256 em cada SOURCES.md)
├── apps/frontend/                  # interface web: React, TypeScript, Vite (src/, src/assets/lina/, src/test/)
├── signer/                         # Offline Signer: CLI local (keygen, sign, verify), ambiente próprio
├── scripts/                        # dev.sh e dev-stack.sh (execução local com um comando) e demonstração signer + backend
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
- Python 3.12 (`apps/backend/.python-version`);
- [nvm](https://github.com/nvm-sh/nvm) com Node.js 24 e npm (para o frontend); verificado com Node 24.22.3 e npm 11.19.1.

```bash
git clone https://github.com/luciana-pereira/verity-platform.git
cd verity-platform
# git switch <branch desta entrega>
(cd apps/backend && uv sync --frozen)
(cd signer && uv sync --frozen)
source ~/.nvm/nvm.sh && nvm install 24 && nvm use 24
(cd apps/frontend && npm ci)
```

`uv sync --frozen` e `npm ci` instalam exatamente o que está em `uv.lock` e `package-lock.json`, sem resolver de novo. Quem só quer executar a aplicação pode pular estes comandos: `scripts/dev.sh` faz as instalações que faltarem (seção "Execução com um comando").

## Configuração de ambiente

`Settings` lê somente variáveis de ambiente; nenhum arquivo `.env` é carregado automaticamente. Variáveis desconhecidas são ignoradas.

| Variável | Valores | Padrão |
|---|---|---|
| `APP_ENV` | `local-dev`, `test`, `demo-public` | `local-dev` |
| `DATABASE_URL` | URL `sqlite:///...` (desenvolvimento) ou `postgresql://...` / `postgres://...` (publicado; normalizada para o driver psycopg 3). Outro esquema é recusado sem repetir a URL (ADR-0004, ADR-0018) | `sqlite:///./data/verity.db` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` |
| `TRUST_ANCHORS_PATH` | Arquivo JSON de âncoras de confiança | ausente |
| `REGISTRY_DOCUMENT_PATH` | Arquivo JSON do documento de registro assinado | ausente |
| `FRONTEND_DIST_PATH` | Diretório do build do frontend (`apps/frontend/dist`), servido em `/` na mesma origem da API (D-FE-2). Ausente: só a API. Diretório inexistente: o backend não inicia. Não defina como vazio | ausente |
| `REGISTRY_MAX_VALIDITY_HOURS` | 1 a 24 (P-TR-01) | 24 |
| `TRUST_CACHE_TTL_SECONDS` | 1 a 300 (P-TR-02) | 300 |
| `TRUST_CLOCK_SKEW_SECONDS` | 0 a 60 (P-TR-03) | 60 |
| `RATE_LIMIT_VERIFICATION_PER_MINUTE` | 1 a 10 000: verificações por minuto por cliente nas duas rotas públicas (P-TR-11). Contador local ao processo | 30 |
| `TRUSTED_PROXY_HOPS` | 0 a 5: proxies confiáveis à frente da aplicação. Com 0, `X-Forwarded-For` é ignorado (pode ser forjado). No Render: 3, como reserva | 0 |
| `CLIENT_IP_HEADER` | `cf-connecting-ip` ou `true-client-ip`: cabeçalho com o endereço do cliente escrito por uma borda que o sobrescreve. Só use atrás dessa borda. No Render: `cf-connecting-ip` (D-HTTP-2) | vazio |
| `INCIDENT_ADMIN_API_ENABLED` | Monta `/api/v1/admin/incidents`. **A API não tem autenticação** (ADR-0011 planejado): só para ambiente local e dados sintéticos; a aplicação recusa subir com `APP_ENV=demo-public` e esta opção ligada | `false` |
| `OUTBOX_DISPATCHER_ENABLED` | Liga o despachante da outbox em processo, que alimenta a projeção de incidentes de Trust (ADR-0015, ADR-0017). Instância única | `false` |
| `OUTBOX_DISPATCH_INTERVAL_SECONDS` | 1 a 3600: intervalo do despachante | 5 |
| `MAX_REQUEST_BODY_BYTES` | 1 024 a 1 048 576: corpo máximo da requisição; acima disso, `413` | 131 072 |

Sem os dois arquivos de Trust, ou com documento inválido, expirado ou com assinatura que não confere, a verificação responde `UNABLE_TO_CONFIRM`. Os formatos estão em `docs/architecture/current-state.md` (Contratos). O documento é sempre assinado fora do backend, pelo Offline Signer. O repositório traz o registro da demonstração pública em `deploy/registry/` (`registry.json` e `anchors.json`, só a chave pública), que vale no máximo 24 h e pode estar vencido quando você clonar. Para uso local, `scripts/dev.sh` gera e assina um registro sintético temporário para a demonstração.

Para usar um arquivo local, copie o exemplo para `.env` na raiz do repositório (o `.env` é ignorado pelo Git) e passe-o com `--env-file`. Em `apps/backend`:

```bash
cp ../../.env.example ../../.env
```

O backend não lê chave privada nem caminho de chave privada (ADR-0013).

## Execução com um comando

Há dois modos, ambos a partir da raiz do repositório e ambos com dados sintéticos.

**Desenvolvimento, frontend e backend juntos com recarga automática:**

```bash
bash scripts/dev-stack.sh        # atalho para: bash scripts/dev.sh --hot
```

O backend sobe em `http://127.0.0.1:8000`, com recarga quando `apps/backend/src` ou `packages/trust-core/src` mudam. O Vite sobe em `http://127.0.0.1:5173`, com proxy de `/api` para o backend. As portas mudam com `VERITY_PORT` e `VERITY_FRONTEND_PORT`. Se um dos dois processos parar, o outro também é encerrado.

**Build servido pelo backend, como em produção:**

```bash
bash scripts/dev.sh
```

O script carrega o nvm e confere Node 24 e npm; confere uv e Python 3.12; instala o que faltar (`uv sync --frozen` no backend e no signer, `npm ci` no frontend); gera uma chave e um registro sintéticos num diretório temporário fora do repositório; aplica as migrações num banco SQLite temporário; compila o frontend; e inicia o backend, que serve a interface e a API na mesma origem. Ao terminar, mostra a URL e exemplos para testar:

```text
Interface: http://127.0.0.1:8000/
API:       http://127.0.0.1:8000/api/v1/health
```

- Escuta somente em `127.0.0.1`; não há opção para expor a aplicação na rede.
- Use `VERITY_PORT=8010 bash scripts/dev.sh` se a porta 8000 estiver ocupada.
- `bash scripts/dev.sh --tampered` assina o registro e o adultera em seguida: toda verificação responde `UNABLE_TO_CONFIRM` com `SIGNATURE_INVALID`, e a interface continua sendo servida.
- Ctrl+C encerra o servidor e apaga a chave, o banco e o registro temporários. Nada disso fica no repositório.
- Os dados são sintéticos (`glina.example`); a chave existe só durante a execução. O script nunca usa chave real nem credencial pessoal.
- Exemplos na interface: `https://glina.example` (`RECOGNIZED`), `antigo@glina.example` (`NOT_RECOGNIZED`, canal revogado), `https://g1ina.example` (`NOT_RECOGNIZED` com aviso de endereço parecido), uma mensagem sem link nem e-mail (`UNABLE_TO_CONFIRM`) e o código de referência `GLN202611`.

## Frontend: build e execução manual

Em `apps/frontend`, com Node 24 (`source ~/.nvm/nvm.sh && nvm use 24`):

```bash
npm ci               # instala do package-lock.json
npm run typecheck    # tsc --noEmit (strict)
npm test             # vitest
npm run build        # gera dist/
```

Para servir o build pelo backend (mesma origem), exporte `FRONTEND_DIST_PATH` e inicie o backend como na seção seguinte, por exemplo `FRONTEND_DIST_PATH=../frontend/dist` em `apps/backend`; o registro assinado precisa estar configurado (`TRUST_ANCHORS_PATH` e `REGISTRY_DOCUMENT_PATH`), senão a interface mostra o registro como indisponível e as verificações respondem "Não foi possível confirmar". Para desenvolver o frontend, mantenha o backend em `127.0.0.1:8000` e execute `npm run dev`: o Vite serve em `http://127.0.0.1:5173` e faz proxy de `/api` para o backend. `?theme=light`, `?theme=dark` ou `?theme=contrast` abre a interface no tema indicado.

## Publicação: Render + Neon

Decidi publicar a demonstração com um único serviço Docker no Render, que serve o frontend e a API na mesma origem, e com o banco PostgreSQL no Neon (D-DEPLOY-2). O `render.yaml` cria só o serviço web; ele não provisiona banco no Render. O passo a passo, os limites dos planos gratuitos e a renovação diária do registro estão em `docs/delivery/deploy-render.md`. Resumo:

1. Na minha estação, crio a chave e o primeiro registro assinado: `bash scripts/renew-registry.sh --init`, e commito `deploy/registry/registry.json` e `anchors.json` (só a chave pública).
2. No Neon, crio o projeto e copio a connection string **Direct** (sem `-pooler`), que já traz `sslmode=require`.
3. No Render, aplico o Blueprint (`render.yaml`) e cadastro `DATABASE_URL` como secret, com a URL do Neon. Ela nunca entra no repositório.
4. A cada deploy, `deploy/entrypoint.sh` executa `alembic upgrade head` e só depois inicia a API. Se a migration falhar, o deploy não é promovido.
5. Antes da apresentação, e a cada 24 h, renovo o registro com `bash scripts/renew-registry.sh` (sem `--init`, que criaria uma chave nova) e publico por PR com o check do registro verde (`docs/operations/registry-renewal.md`).

Uso a URL Direct, e não a pooled, porque as migrations dependem de `pg_advisory_lock` de sessão e a aplicação define `statement_timeout` no parâmetro `options`; o pooler do Neon (PgBouncer em modo transação) não suporta nenhum dos dois.

O registro assinado vale no máximo 24 h; vencido, tudo responde `UNABLE_TO_CONFIRM`. A chave privada nunca vai ao repositório nem ao servidor. Para testar a imagem inteira, com um PostgreSQL real em container e uma chave efêmera: `bash scripts/smoke-image.sh`. A demonstração está publicada em https://verity-vxp8.onrender.com; o frontend também está em https://verity-platform-two.vercel.app/, que encaminha `/api` ao Render (`apps/frontend/vercel.json`). O Render publica automaticamente cada commit em `master` (`autoDeployTrigger: commit`), sem esperar os checks do GitHub, então só mescle com os checks verdes.

### Redes EVM públicas, somente leitura (ADR-0005 emenda D3, ADR-0020)

**Análise estática:** aceita Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161), Base (8453) e o Anvil local (31337).

**Consulta de transações publicadas** nessas cinco redes (`POST /api/v1/transactions/lookups`), por adaptadores independentes no backend:
- `eth_chainId` conferido antes de ler;
- RPC primário e secundário com allowlist de hosts, timeout e no máximo uma nova tentativa;
- circuit breaker por endpoint;
- Blockchain Reader (ADR-0026): gás, taxas e cabeçalho do bloco conferidos contra a transação e o receipt, e limite de chamadas de saída por endpoint;
- só as redes de `EVM_RPC_ENABLED_CHAINS` leem. O padrão é Ethereum, Polygon e Base; BNB Smart Chain e Arbitrum One ficam desabilitadas até serem incluídas.

**Limites:**
- A VERITY não assina, não transmite e não simula nada nessas redes, e o usuário nunca informa endpoint.
- Os provedores são configurados só por variáveis do backend (`EVM_RPC_*`). Sem eles, a rede aparece como "não configurada" e nada é inferido.
- Nenhum provedor está configurado nesta entrega.

**Testes:** com RPC simulado e com Anvil local que se apresenta como chain ID 1. Nenhum teste fala com rede pública.

**Mais detalhes:** provedores verificados, limites, custos e variáveis em `docs/operations/evm-rpc.md`.

**ABI complementar do Sourcify v2 (ADR-0021, desligada por padrão):** com `SOURCIFY_ENABLED=true`, a consulta de uma transação publicada pode nomear os parâmetros da chamada com a ABI verificada no Sourcify.
- **Rótulo:** a informação aparece em bloco próprio, "Fonte externa: Sourcify", com a rede, o endereço, o nível de correspondência (`exact_match` ou `match`) e o horário.
- **Validação:** a ABI só é usada se a rede, o endereço e o hash do bytecode baterem com a cadeia.
- **Proxies:** EIP-1967 de implementação são resolvidos; beacon, não.
- **Não é prova de legitimidade:** código verificado não indica contrato seguro nem legítimo. A classificação de risco continua vindo só do catálogo e das regras da VERITY.
- **Dados enviados:** só rede e endereço públicos. Não há chave.
- **Detalhes:** `docs/operations/evm-rpc.md`.

### Simulador EVM isolado (ADR-0024, proposto; não publicado)

`apps/evm-simulator/` é um serviço separado: uma API FastAPI na porta pública e um Anvil só em `127.0.0.1:8545`, chain ID 31337.
- **O que faz:** implanta o token sintético `DemoToken` por transação real e executa cenários de `approve`, `transfer`, `transferFrom` e valor nativo. Cada execução roda sob snapshot e mostra hash, receipt e o estado antes e depois. O estado é restaurado em seguida.
- **Interface:** a tela Transações ganha o painel "Executar na EVM local de demonstração", que só aparece ativo com `VITE_EVM_SIMULATOR_API_URL` definida no build. Sem ela, a tela diz que o simulador não está configurado e nada é executado.
- **Testes:** 69 locais, com Anvil real, em 2026-12-04.
- **Para publicar:** a aceitação do ADR-0024 e a atualização da regra `40-evm`. O Hugging Face exige plano pago para Space Docker. A alternativa sem custo, um segundo serviço free no Render, divide as 750 horas mensais com a VERITY.
- **Detalhes:** `docs/operations/evm-simulator.md`.

### Resumo opcional da Lina por IA (ADR-0008, emenda; desligado por padrão)

Variáveis, só no backend: `GEMINI_API_ENABLED` (padrão `false`), `GEMINI_API_KEY` (secret), `GEMINI_MODEL` (sem padrão), `GEMINI_TIMEOUT_SECONDS` (padrão 2, máximo 2) e `GEMINI_CACHE_TTL_SECONDS` (padrão 600).
- **Configuração inválida:** deixa o resumo indisponível e não impede a aplicação de subir.
- **Rota:** `POST /api/v1/lina/evidence-summaries`.
- **Privacidade, limites, ativação local e no Render:** `docs/operations/lina-ai-summary.md`.

### Roteador Unificado de Entidades (ADR-0028; evidências desligadas por padrão)
`POST /api/v1/verifications/entities` aceita 10 tipos: link, domínio, e-mail, telefone, código de referência, mensagem, carteira ou transação, QR Code (texto decodificado), selo e código de sessão.
- **Veredito:** continua sendo o do registro assinado, calculado localmente.
- **Evidências:** com `IDENTIFICATION_EVIDENCE_ENABLED=true`, o bloco `identification` traz o titular informado pelo RDAP (só pessoa jurídica), fatos de DNS, feed local, base CVM/BCB e leitura EVM, com fonte e horário de cada consulta.
- **O que sai da VERITY:** só domínio registrável, endereço e hash EVM. Pix, selo, telefone e códigos são avaliados localmente.
- **Aviso:** identificação técnica não equivale a canal oficial nem a segurança.

Detalhes: `docs/operations/entity-identification.md`.

### Lina conversacional (ADR-0027; desligada por padrão)
Com `LINA_CHAT_AI_ENABLED=true` e o Gemini da seção anterior configurado, o chat da Lina passa a conversar em linguagem natural sobre a VERITY.
- **Mesma integração:** usa a mesma porta, o mesmo adaptador e as mesmas variáveis `GEMINI_*`.
- **Memória curta:** só no servidor e só em memória, por conversa, até 30 minutos.
- **Privacidade:** dados pessoais detectados são removidos antes do envio.
- **Rótulo:** cada resposta gerada é marcada como IA.
- **Sem IA ou com falha:** o chat responde pelo catálogo revisado, com aviso.
- **Sem decisões:** pedidos para decidir autenticidade ou segurança continuam recusados sem consultar o modelo.

- **Contexto das análises (Fase 4):** com a IA ligada, a Lina explica a última verificação, análise de transação ou consulta on-chain feita na tela.
  - Ela usa só uma projeção autorizada do resultado determinístico, guardada no servidor por 30 minutos e presa à conversa.
  - Sem valores consultados, endereços ou hashes.
  - Ela não altera nem substitui o resultado.

Detalhes, limites e privacidade: `docs/operations/lina-conversational.md`.

### Incidentes em modo público (ADR-0025, proposto; desligado por padrão)

Com `INCIDENT_PUBLIC_READ_ENABLED=true`, a consulta de incidentes fica aberta e criar ou alterar exige `Authorization: Bearer <token>`. O servidor guarda só o SHA-256 do token (`INCIDENT_ADMIN_TOKEN_SHA256`).
- **Respostas:** sem o hash configurado, a escrita responde 503; sem token ou com token errado, 403.
- **Sem login:** não há tela de login e a credencial nunca vai ao frontend.
- **Limite:** não implementa o ADR-0011 (sessão, CSRF, MFA e papéis continuam ausentes).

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

Verificação de um identificador:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/verifications \
  -H 'Content-Type: application/json' \
  -d '{"input_type": "DOMAIN", "value": "exemplo.test"}'
```

Sem registro configurado, a resposta é `UNABLE_TO_CONFIRM` com `REGISTRY_UNAVAILABLE`, e as rotas `/api/v1/registry/*` respondem 503.

### Demonstração com o Offline Signer

Depois de `uv sync --frozen` em `apps/backend` e em `signer`, a partir da raiz do repositório:

```bash
bash scripts/demo-offline-signer.sh
```

O script cria, num diretório temporário fora do repositório, uma chave e um registro sintéticos, assina com o signer e consulta o backend: o documento íntegro dá `RECOGNIZED`, e o adulterado dá `UNABLE_TO_CONFIRM` com `SIGNATURE_INVALID`.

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

A suíte também roda em **PostgreSQL real**: os testes de persistência e de API usam a fixture `database_url`, que executa cada teste em SQLite e, quando `VERITY_TEST_POSTGRES_URL` está definida, em PostgreSQL (sem ela, essas variantes são ignoradas, nunca simuladas). Da raiz do repositório:

```bash
bash scripts/test-postgres.sh            # sobe um PostgreSQL descartável em container e roda a suíte
python3 scripts/scan-secrets.py          # varredura de segredos na árvore atual
python3 scripts/scan-secrets.py --history  # e em todo o histórico alcançável
```

Offline Signer, em `signer`:

```bash
uv sync --frozen
uv run pytest
uv run ruff check .
uv run mypy
uv lock --check
```

Frontend, em `apps/frontend` (Node 24):

```bash
npm ci
npm run typecheck   # tsc --noEmit (strict)
npm test            # vitest (jsdom)
npm run build
npm audit           # vulnerabilidades conhecidas (consulta o registro npm)
```

Integridade dos vetores JCS de terceiros, a partir da raiz do repositório:

~~~bash
cd packages/trust-core/test-vectors/jcs/rfc8785-cyberphone
grep -E '^[0-9a-f]{64}  ' ../SOURCES.md | sha256sum -c
~~~

Os testes de integração usam um SQLite temporário por teste; nenhum banco é criado no repositório.

Última execução local registrada (WSL Ubuntu 24.04, 2026-12-03; detalhes em `docs/delivery/d10-completion-matrix.md`, seção 3):
- backend em SQLite no commit `18b1f4e`: 1637 aprovados, 170 ignorados (as variantes PostgreSQL, sem `VERITY_TEST_POSTGRES_URL`);
- frontend e signer no commit `bc498da`, com o mesmo código: 112 de 112 e 44 de 44;
- laboratório: 13 de 13;
- varredura de segredos da árvore atual: sem achado.

Essas execuções não são resultados de produção nem do GitHub Actions. Histórico mais antigo, para referência: execução anterior, sem log versionado e anterior às mudanças de Incident Response e Trust (a rodada de 2026-12-02 está em `docs/delivery/validation-run-2026-12-02.md`: 1188 aprovados e 119 ignorados em SQLite, 1024 aprovados em PostgreSQL real, Ruff e mypy ainda com apontamentos; plano em `docs/delivery/d10-plan-until-2026-12-03.md`): `uv run pytest` reportou 692 testes aprovados no backend, 32 no signer e 22 no frontend, e Ruff, mypy, `npm run typecheck` e o build terminaram sem erros.

Estratégia de testes: `docs/testing/test-strategy.md`.

## Segurança, privacidade e limitações

Este projeto é um MVP de Hackathon. **Não passou por auditoria de segurança independente e não declara conformidade com nenhum padrão.** Os controles previstos e seus estados estão em `docs/security/security-controls.md`; o modelo de ameaças está em `docs/security/threat-model.md`.

Medidas presentes nesta branch:

- segredos fora do Git: `.env`, chaves e bancos locais estão no `.gitignore`; `.env.example` só tem valores não secretos;
- logs com mascaramento de campos sensíveis (tokens, senhas, cookies, texto de mensagem, calldata);
- eventos de integração recusam chaves sensíveis no payload;
- contadores sem dados individuais;
- `/api/v1/health` sem versão, ambiente ou detalhes internos;
- dependências fixadas com hashes e verificáveis com pip-audit e `npm audit`, e varredura de segredos na árvore e no histórico (`scripts/scan-secrets.py`); o workflow `.github/workflows/ci.yml` roda tudo isso (as execuções no GitHub não estão comprovadas neste documento);
- rate limit de 30 verificações por minuto por cliente nas rotas públicas (`429` com `Retry-After`), limite de corpo de 128 KiB (`413`), erro `500` genérico sem detalhes internos e cabeçalhos de segurança também nas respostas JSON (HSTS só em `demo-public`);
- banco indisponível: sem registro validado em cache, a aplicação falha fechada (registro indisponível e `UNABLE_TO_CONFIRM`); um registro já validado segue valendo até o fim do cache de 5 minutos; nenhuma mensagem repete host nem credenciais do banco;
- imagem de publicação sem o Offline Signer, sem chaves e sem testes, executada por um usuário sem privilégio, que recusa iniciar sem PostgreSQL;
- frontend servido na mesma origem da API, com `Content-Security-Policy` (sem scripts nem estilos inline, sem incorporação em outros sites), `nosniff`, `Referrer-Policy: no-referrer` e sem CORS (D-FE-2);
- interface que nunca mostra resultado positivo quando o serviço falha ou responde fora do contrato, e que não guarda o texto da mensagem no navegador;
- `scripts/dev.sh` escuta só em `127.0.0.1` e usa chave e dados sintéticos temporários.

Limitações conhecidas:

- não há autenticação nem autorização; o rate limit cobre só as rotas públicas de verificação e o contador é local ao processo (instância única); CORS não está configurado (mesma origem); não há evidência pública de execução do CI no GitHub;
- sinais Unicode são heurísticos: não detectam typosquatting nem homóglifos fora do `confusables.txt`; ausência de sinal não indica segurança;
- o cache do documento de registro fica em memória (instância única);
- checkpoints da auditoria não são assinados; a cadeia detecta alteração e truncamento até o último checkpoint conhecido, mas registros posteriores podem ser removidos sem detecção (ADR-0012);
- os triggers de somente inserção bloqueiam `UPDATE` e `DELETE` comuns, mas não impedem quem pode remover os triggers ou acessar diretamente o banco;
- uma única instância, sem escala horizontal: o cache do registro e o rate limit vivem no processo (ADR-0004, ADR-0018);
- nos planos gratuitos, o serviço do Render hiberna após 15 min sem tráfego e o compute do Neon suspende após 5 min sem uso, o que soma latência na primeira requisição; o Neon gratuito não tem backups agendados; nenhum dos dois garante disponibilidade (conferido em 2026-12-01; veja `docs/delivery/deploy-render.md`);
- o registro assinado vale no máximo 24 h e precisa ser renovado pela custodiante (`scripts/renew-registry.sh`);
- o registro de demonstração (`deploy/registry/registry.json`, sequência 3) vence em 2026-12-04T20:03:27Z (17h03 de 04/12 em Brasília) e precisa ser renovado pela custodiante antes disso e a cada 24 h durante a avaliação (Q-OPS-1);
- o psycopg (LGPL-3.0-only, copyleft fraco) é usado como biblioteca, sem modificação. Em 03/12/2026 a organização esclareceu que a LGPL não está entre as licenças vedadas pelos itens 9.5 e 13.5 (`docs/compliance/license-audit.md`, seção 0);
- o laboratório de segurança é montado e executado pela própria equipe (Edital nº 01/2026, Versão 2, itens 4.5 e 20.2): o OWASP Juice Shop, aplicação de treinamento deliberadamente vulnerável, v19.0.0, por digest, em ambiente isolado, com massa de teste sintética. Ele **não faz parte da aplicação VERITY** nem da demo pública. A organização confirmou em 03/12/2026 que ele não precisa ser publicado; relatórios, testes e evidências ficam no repositório. Nenhum sistema da GLINA, da Plataforma, de outras equipes ou de terceiros é testado. Hoje há 2 achados (LAB-001 e LAB-002); a matriz de ameaças sugerida pelo guia (outro perfil, sessão, segredo) ainda não está coberta (`docs/delivery/d10-completion-matrix.md`);
- as redes públicas (Ethereum, Polygon, BNB Chain, Arbitrum One e Base) são só lidas, nunca escritas. A leitura depende de provedor RPC configurado no backend e confia nele (sem prova de consenso). Não há integração com Sepolia, que não está na decisão D3;
- todos os dados previstos para a demonstração são sintéticos; não há integração com sistemas reais da Glina ou de terceiros.

## Uso de IA no desenvolvimento

Quero deixar claro como a IA entrou neste projeto, e onde ela não entra. A organização esclareceu em 03/12/2026 que a garantia dos termos de uso (item 9.4) vale para os resultados de IA incorporados à Solução, e que ferramentas usadas só para pesquisa e discussão também devem ser declaradas na página do projeto (item 9.2, vii).

| Uso | Ferramenta | Finalidade | Resultado incorporado à Solução? |
|---|---|---|---|
| Desenvolvimento assistido | Kiro (IDE e agente de IA; o modelo é escolhido pela própria ferramenta) | Testes, scripts, workflows e documentação, sempre sob meu pedido e revisão | Sim: testes e documentos deste repositório |
| Revisão e auditoria | Kiro | Auditorias somente de leitura, revisão de licenças, conferência do estado da entrega e de documentação pública de terceiros (por exemplo, provedores de KMS) | Só como texto de documentação, depois da minha revisão |
| Pesquisa e discussão | Declaradas na página do projeto na Plataforma (item 9.2, vii); não estão listadas aqui | Pesquisa e discussão, sem conteúdo incorporado | Não |
| Resumo opcional da Lina, no produto | Gemini API, uso gratuito; o modelo é escolhido em `GEMINI_MODEL` | Reescrever em linguagem simples os códigos de um resultado já calculado (experimental, desligado por padrão) | Sim, quando ativado: o texto aparece rotulado como IA e não altera o resultado |

- **No desenvolvimento:** o testes e parte da documentação foram produzidos com assistência de ferramentas de IA. Eu conduzi o trabalho por etapas, defini o escopo de cada uma e autorizei os commits e as integrações depois de ler os relatórios e os resultados dos testes.
- **Nas decisões:** as decisões técnicas foram aprovadas por mim e estão registradas em `docs/architecture/decision-register.md` e nos ADRs. Quando uma decisão muda, ela ganha um registro novo, em vez de uma alteração silenciosa.
- **Na origem dos documentos:** parte dos documentos em `docs/` e `specs/` vem de um pacote Blueprint incorporado ao repositório; os demais foram criados ou alterados depois, com assistência de IA.
- **No produto:** o VERITY não usa IA para decidir autenticidade, risco ou fraude (ADR-0008). Os estados e motivos vêm de regras determinísticas, e a Lina apresenta mensagens pré-aprovadas (ADR-0007).
- **Resumo opcional por IA (experimental, desligado por padrão):** com `GEMINI_API_ENABLED=true`, a Lina pode mostrar um resumo gerado pelo Gemini API (uso gratuito).
  - **Separado:** aparece em bloco próprio, rotulado como IA, abaixo da explicação determinística, que nunca é substituída.
  - **Entrada:** o modelo recebe só códigos enumerados (estado, motivos, completude, sinais e idioma), nunca o que o usuário digitou ou colou.
  - **Validação:** a resposta é validada antes de aparecer e descartada se houver dúvida.
  - **Privacidade:** no uso gratuito, o Google pode usar o conteúdo enviado para melhorar seus produtos; por isso só códigos são enviados.
  - **Escopo:** a IA não participa de decisões, da análise de transações nem da classificação de risco.
  - **Situação:** implementado e testado com provedor simulado; não validado com o provedor real nem ativado na demo pública.
  - **Configuração e ativação:** `docs/operations/lina-ai-summary.md`.
- **Nos limites:** assistência de IA não substitui revisão independente. O projeto não passou por auditoria de segurança externa, e não declaro conformidade com nenhum padrão.

## Licenças e terceiros

- Código do repositório: MIT (`LICENSE`).
- Vetores JCS de `packages/trust-core/test-vectors/jcs/rfc8785-cyberphone/`: Apache License 2.0, Copyright 2018 Anders Rundgren, sem modificação; não são relicenciados como MIT (`packages/trust-core/test-vectors/jcs/SOURCES.md`).
- Tabela do Apêndice B da RFC 8785 transcrita com citação.
- Vetores Ed25519 do Wycheproof (Apache License 2.0), vetores WHATWG URL e IDNA do web-platform-tests (3-Clause BSD; dados derivados do Unicode) e dados Unicode 15.0.0 usados em execução (Unicode License v3); origem e SHA-256 nos `SOURCES.md` indicados em `THIRD_PARTY_NOTICES.md`.
- Dependências Python do backend e do Offline Signer: licenças permissivas, exceto MPL-2.0 (copyleft fraco, por arquivo) em `certifi` e `pathspec`, usadas só em desenvolvimento; inventário em `THIRD_PARTY_NOTICES.md`.
- Driver PostgreSQL: `psycopg` e `psycopg-binary` 3.3.9 são LGPL-3.0-only, usados como biblioteca e sem modificação; o wheel binário embute `libpq`, OpenSSL e outras bibliotecas com licenças próprias (`THIRD_PARTY_NOTICES.md`).
- Mascote Lina: os 10 PNGs originais do kit oficial do Hacklab Glina estão em `apps/frontend/src/assets/lina/`, sem modificação (SHA-256 em `SOURCES.md`). Eles seguem os termos do kit (`LEIA-ME.txt`), **não** a licença MIT do repositório.
- Dependências npm do frontend (138 pacotes no `package-lock.json`): React, React DOM e Scheduler (MIT) no build; as demais só em desenvolvimento, com licenças permissivas, exceto MPL-2.0 (copyleft fraco, por arquivo) em pacotes de desenvolvimento; inventário em `THIRD_PARTY_NOTICES.md`.

- Laboratório (não faz parte da Solução): OWASP Juice Shop, aplicação de treinamento, v19.0.0, imagem por digest, nunca copiada para este repositório nem para a imagem da VERITY (`THIRD_PARTY_NOTICES.md`).
- **Esclarecimento da organização (03/12/2026)** (`docs/compliance/license-audit.md`, seção 0). Nada aqui é parecer jurídico.
  - A vedação dos itens 9.5 e 13.5 alcança componentes incorporados à Solução.
  - Ferramentas usadas só em desenvolvimento, compilação e testes locais são permitidas se não forem incorporadas nem distribuídas e se forem declaradas com suas licenças (inventário "desenvolvimento" em `THIRD_PARTY_NOTICES.md`).
  - A LGPL não está entre as licenças vedadas, então o uso é autorizado segundo a interpretação comunicada. O `psycopg` (LGPL-3.0-only, copyleft fraco, não permissivo) foi mantido (Q-LIC-1).
- **Em aberto:** B-3, política de publicação da base ODbL (CVM/BCB). Não houve autorização sobre ODbL; o ETL não foi executado em modo `publish`.

## Documentação

| Tema | Documento |
|---|---|
| Produto | `docs/product/product-brief.md` |
| Arquitetura | `docs/architecture/blueprint.md`, `c4.md`, `context-map.md`, `data-model.md`, `sequences.md`, `deployment.md`, `quality-attributes.md` |
| Decisões | `docs/architecture/decisions/` (ADR-0001 a ADR-0023), `docs/architecture/decision-register.md` |
| Domínio | `docs/domain/` |
| Segurança | `docs/security/security-controls.md`, `threat-model.md`, `key-management.md` |
| Testes | `docs/testing/test-strategy.md` |
| Estado atual | `docs/architecture/current-state.md` |
| Regras de engenharia | `docs/delivery/engineering-rules.md` |
| Entrega | `docs/delivery/d10-completion-matrix.md` (situação de cada requisito), `docs/delivery/prd-validation-checklist.md`, `docs/delivery/release-checklist.md` |
| Laboratório e regressões do D-10 | `lab/README.md`, `lab/findings/`, `docs/security/d10-lab-test-matrix.md` |
| Licenças | `docs/compliance/license-audit.md`, `THIRD_PARTY_NOTICES.md` |
| Renovação do registro | `docs/operations/registry-renewal.md` |
| Execução local | `docs/operations/local-development.md` (scripts, portas, execução manual e solução de problemas) |
| Publicação (Render + Neon) e renovação do registro | `docs/delivery/deploy-render.md` |
| Specs | `specs/trust-verification/`, `specs/transaction-intelligence/`, `specs/security-lab/`, `specs/incident-response/` |
