# Incident Response: módulo implementado

Status: **parcial**. Este documento descreve só o que existe. O modelo completo (papéis, playbook, evidências, revogação, encerramento com critérios) continua em `docs/domain/incident-response.md` e `specs/incident-response/`, com status `planned`. Nenhum requisito daquelas especificações foi marcado como implementado.

Legenda: as seis categorias de `specs/incident-response/implementation-status.md` e de `docs/delivery/d10-completion-matrix.md` (`IMPLEMENTED_PENDING_VALIDATION`, `PARTIALLY_IMPLEMENTED`, `NOT_IMPLEMENTED`, `BLOCKED`, `VALIDATED`, `PLANNED`). **Nenhum item foi promovido a `VALIDATED`**: os testes passaram em 2026-12-02 (`docs/delivery/validation-run-2026-12-02.md`), mas os logs ainda não foram arquivados e Ruff e mypy têm apontamentos.

## 1. Objetivo

Registrar incidentes de segurança de demonstração, acompanhar o status de cada um e manter um histórico que só recebe novos registros. Quando um incidente é declarado ou encerrado, o módulo publica um evento de integração que alimenta a projeção local de incidentes ativos em Trust (ADR-0017). O módulo cobre a jornada 3 do produto ("responder a incidente") apenas em registro, estado, linha do tempo e esses eventos.

## 2. Arquitetura

O módulo segue o padrão dos demais contextos (ADR-0001, ADR-0002): `presentation → application → domain`, com `infrastructure` implementando a porta definida em `application`.

| Camada | Arquivos (em `apps/backend/src/verity/incident_response/`) | Responsabilidade |
|---|---|---|
| `domain/` | `enums.py`, `errors.py`, `model.py` | Severidade, prioridade, status, tabela de transições, validações, `Incident`, `IncidentEvent`, `IncidentSummary`. Sem framework nem banco. |
| `application/` | `ports.py`, `commands.py`, `queries.py` | Porta `IncidentRepository`; casos de uso `CreateIncident`, `TransitionIncident`, `GetIncident`, `ListIncidents`, `ListIncidentEvents`, `GetIncidentSummary`. |
| `infrastructure/` | `orm.py`, `repository.py` | Tabelas `ir_*` e `SqlIncidentRepository` (transações, auditoria, outbox, concorrência). |
| `presentation/` | `api.py` | Schemas Pydantic, rotas e mapeamento de erros. |

A composição está em `apps/backend/src/verity/main.py`: uma única engine e uma única fábrica de sessões por processo, compartilhadas com Trust; o relógio é o `ClockPort` do Shared Kernel e os identificadores vêm de `new_id()` (UUID v4).

Incident Response e Trust **não se importam**: a ligação é só o contrato dos eventos (`specs/incident-response/integration-events.md`), verificado por teste de arquitetura.

## 3. Modelo de domínio

- **Severidade:** `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`. **Prioridade:** `P1` a `P4`. A severidade `LOW` a `CRITICAL` é o vocabulário canônico desde 2026-12-04 (ADR-0019, D-IR-4). A especificação ainda usa `SEV1` a `SEV3`, e a correspondência entre os dois depende de decisão de negócio; ver `specs/incident-response/implementation-status.md`.
- **Status e transições permitidas** (qualquer outra gera `InvalidIncidentTransitionError`, HTTP 409):

| De | Para |
|---|---|
| `OPEN` | `INVESTIGATING` |
| `INVESTIGATING` | `CONTAINMENT`, `RESOLVED` |
| `CONTAINMENT` | `INVESTIGATING`, `RESOLVED` |
| `RESOLVED` | `INVESTIGATING`, `CLOSED` |
| `CLOSED` | (nenhuma: **estado terminal**) |

- **`CLOSED` é terminal** (ADR-0019, `Accepted` em 2026-12-04; I-IR-08). Não há reabertura: o domínio recusa a transição, o repositório não grava e um trigger do banco recusa o UPDATE. Uma nova ocorrência é um novo incidente, com novo `incident_id`. A relação entre ocorrências não está modelada.
- **Invariantes:** título de 1 a 160 caracteres; descrição até 5000; categoria e origem de 1 a 64 caracteres; datas com fuso; `closed_at` existe se, e somente se, o status é `CLOSED`; motivo da transição até 500 caracteres.
- **Versão do agregado (`aggregate_version`):** `Incident.version`, persistida em `ir_incidents.version`. Começa em `1` e sobe em `1` a cada transição válida. Sustenta o controle otimista de concorrência e é a versão levada nos eventos de integração. É distinta de `event_version` (versão do schema do evento).
- **Eventos da timeline:** `CREATED` (um por incidente) e `STATUS_CHANGED`, com status anterior, novo status e motivo opcional.
- **Painel:** `critical_active` conta incidentes `CRITICAL` que não estão `CLOSED`.

## 4. Modelo de persistência

Cadeia de migrations (uma única head, `0005_trust_active_incidents`): `0001_shared_kernel`, `0002_trust_watermarks`, `0003_incident_response`, `0004_incident_closed_terminal`, `0005_trust_active_incidents`. **Nenhuma foi aplicada nesta entrega.**

- `0003`: `ir_incidents` e `ir_incident_events`. Datas em texto RFC 3339 UTC com microssegundos e `Z` (a ordem lexicográfica é a cronológica, em SQLite e PostgreSQL). Constraints de valores, texto obrigatório, `version >= 1` e `closed_at` coerente com o status; triggers que recusam UPDATE, DELETE (e TRUNCATE no PostgreSQL) em `ir_incident_events`; chave estrangeira `RESTRICT`; `position` ordena a timeline e é única por incidente.
- `0004`: trigger `ir_incidents_closed_is_terminal`, que recusa qualquer UPDATE de uma linha de `ir_incidents` cujo status atual seja `CLOSED`. SQLite: `RAISE(ABORT)`. PostgreSQL: função `ir_reject_closed_incident_update` com `ERRCODE integrity_constraint_violation`. O downgrade remove o trigger e a função.
- `0005`: `trust_active_incidents` (projeção de Trust; ver `specs/incident-response/trust-projection.md`).
- **Determinismo da `0001`:** ela importava o catálogo de tipos de evento do código (`INTEGRATION_EVENT_TYPES`) para montar o CHECK `ck_outbox_integration_only`. A lista passou a ser congelada na própria migration (`EVENT_TYPES_AT_0001`, os mesmos nove tipos, na mesma ordem, **DDL idêntico**). Para bancos já migrados nada muda. Um teste compara a lista com o catálogo do código e falha se divergirem: um tipo novo exige uma migration que recrie o CHECK (no SQLite, reconstruindo a tabela). A `0001` ainda importa `append_only_statements` de `shared/infrastructure/db.py` para os triggers de auditoria; esse acoplamento continua e está registrado como limitação.
- **SQLite e PostgreSQL:** as migrations `0003` a `0005` têm estratégia por dialeto apenas nos triggers (`0003`, `0004`). Não foi preciso reconstruir nenhum CHECK.

## 5. Fluxos

**Criação** (`POST /api/v1/admin/incidents`): monta o `Incident` em `OPEN` e o evento `CREATED`; o repositório grava, em uma transação, o incidente, o evento, a auditoria `INCIDENT_DECLARED` e o evento de integração `IncidentDeclared` na outbox.

**Transição** (`POST /api/v1/admin/incidents/{id}/transitions`): o caso de uso lê o incidente, confere `expected_version` quando informado, aplica a transição no domínio e chama o repositório. Este executa, na mesma transação, `UPDATE ... WHERE id = ? AND version = <versão lida>`, a inserção do evento, a auditoria `INCIDENT_STATUS_CHANGED` e, ao entrar em `CLOSED`, o evento `IncidentClosed`. Sem linha atualizada: 404 (não existe) ou 409 `VERSION_CONFLICT`. Transição a partir de `CLOSED`: 409 `INVALID_TRANSITION`, sem nenhuma escrita.

**Timeline** (`GET /api/v1/admin/incidents/{id}/timeline`): eventos ordenados por `position`.

## 6. Auditoria e outbox

- **Auditoria** (ADR-0012): `SqlAuditLog`, na sessão da transação. Sem autenticação, o ator é o identificador técnico `system:incident-response`, que não representa uma pessoa. Texto livre do usuário não entra na auditoria.
- **Outbox** (ADR-0015): só `IncidentDeclared` e `IncidentClosed`, com `aggregate_version`, `occurred_at` do fato e sem título, descrição ou motivos. Contrato completo, tipos, obrigatoriedade e regras de compatibilidade em `specs/incident-response/integration-events.md`.
- **Despachante:** `OutboxDispatcher` entrega pelo menos uma vez. Evento de tipo **sem handler** não é marcado como entregue: fica pendente, a tentativa é contada e o erro vai ao log. Com `scope`, o despachante só é construído se todo tipo do escopo tiver handler. O laço periódico (`OutboxRunner`) só sobe com `OUTBOX_DISPATCHER_ENABLED` e é desligado por padrão.
- **Consumidor em Trust:** `trust.incident_projection` aplica os eventos na projeção com `process_once`; escrita, marca de processado e marca de entrega ficam na mesma transação.

## 7. Endpoints (administrativos, sem autenticação)

| Método | Rota | Resposta |
|---|---|---|
| `POST` | `/api/v1/admin/incidents` | 201 com o incidente e cabeçalho `Location` |
| `GET` | `/api/v1/admin/incidents` | 200 com `items`, `total`, `limit`, `offset` |
| `GET` | `/api/v1/admin/incidents/summary` | 200 com totais por status e `critical_active` |
| `GET` | `/api/v1/admin/incidents/{id}` | 200 com o incidente |
| `POST` | `/api/v1/admin/incidents/{id}/transitions` | 200 com o incidente atualizado |
| `GET` | `/api/v1/admin/incidents/{id}/timeline` | 200 com `incident_id` e `events` |

**Mudança incompatível:** as rotas deixaram de existir em `/api/v1/incidents` (o módulo ainda não tinha sido publicado) e passaram a `/api/v1/admin/incidents`. O frontend foi atualizado.

Parâmetros da listagem: `status`, `severity`, `priority`, `q` (até 100 caracteres; busca sem diferenciar maiúsculas em id, título, categoria e origem, com `%` e `_` tratados como texto), `limit` (1 a 100, padrão 50) e `offset`. Cada incidente traz `allowed_transitions`, calculado pelo domínio (vazio em `CLOSED`).

Erros (`{"detail", "code"}`): 404 `INCIDENT_NOT_FOUND`, 409 `INVALID_TRANSITION` ou `VERSION_CONFLICT`, 422, 429, 503 `STORE_UNAVAILABLE` e 500 genérico. Não existe rota para apagar incidentes, alterar a timeline ou enviar arquivos.

## 8. Segurança e limitações

- **Sem autenticação, sem sessões, sem CSRF, sem papéis.** ADR-0011 está planejado e nada disso existe. A API administrativa **não é protegida**. Por isso:
  - ela só é montada com `INCIDENT_ADMIN_API_ENABLED=true` (padrão: desligada, as rotas respondem 404);
  - a aplicação **recusa subir** com `APP_ENV=demo-public` e a opção ligada;
  - o frontend mostra o aviso e, com a API desligada, uma mensagem própria;
  - não há verificação de cabeçalho que simule autenticação.
  Mesmo ligada, a API só serve para dados sintéticos em ambiente local. Isso não satisfaz as exigências de papéis e separação de funções de `specs/incident-response/` (`BLOCKED`).
- **Rate limit** nas duas rotas de escrita, no mesmo balde, com o limite por cliente de `RATE_LIMIT_VERIFICATION_PER_MINUTE` (padrão 30). O contador é local ao processo e só vale para instância única.
- **Entrada:** Pydantic com campos extras proibidos e strings estritas; categoria e origem são códigos em maiúsculas; título, descrição e motivo recusam marcação HTML e caracteres de controle; corpo limitado a `MAX_REQUEST_BODY_BYTES`.
- **Auditoria:** o ator é técnico. A cadeia detecta alteração até o último checkpoint, e o checkpoint **não é assinado** (sem `AUDIT_CUSTODIAN` nem perfil de auditoria no Offline Signer).
- **SoD, quórum e `AUDIT_CUSTODIAN`:** nada implementado (`specs/incident-response/sod-and-quorum.md`).
- **Concorrência da auditoria:** escritas simultâneas podem colidir na sequência da cadeia; o repositório repete a transação até três vezes antes de responder 503.
- **Fora do escopo desta entrega:** playbook, ações, papéis, evidências, comunicações, revogação em Trust, encerramento com critérios e resultado, consulta "incidente ativo?" e `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`, série de latência e alertas, notificações e textos em inglês e espanhol.

## 9. Frontend

Seção "Resposta a incidentes" (`apps/frontend/src/features/incident-response/`), com atalho "Incidentes" no menu. Consome `/api/v1/admin/incidents` por caminho relativo, sem URL fixa e sem variável de ambiente. Contém indicadores, lista com filtros, busca e paginação, detalhes, timeline, criação e ações de status com confirmação. Incidente encerrado não oferece ações e explica que o estado é terminal; encerrar avisa que é definitivo. Com a API desligada (404), mostra a mensagem própria e nenhum dado inventado.

**Roteiro dos primeiros 30 minutos (2026-12-02).** O detalhe do incidente mostra um checklist de seis períodos (00–05, 05–10, 10–15, 15–20, 20–25 e 25–30 min), cada um com responsável, ações, evidências a registrar, critério de conclusão e estado em texto (Concluída, Em andamento, Pendente ou Fora do prazo). O tempo decorrido vem do `created_at` do incidente (e congela em `closed_at`). As marcações do operador ficam só no navegador (`localStorage`, sem dados do incidente) e não são compartilhadas entre pessoas. O roteiro é apoio operacional: não envia mensagens, não revoga registros, não assina e não executa transações; a revogação segue a aprovação do ADR-0014 fora desta tela. Código: `features/incident-response/FirstThirtyMinutes.tsx` e `playbook.ts`; testes em `first_thirty_minutes.test.tsx`. Revisado visualmente em 1366 px e 320 px; sem teste em dispositivo real.

## 10. Variáveis de ambiente

| Variável | Padrão | Efeito |
|---|---|---|
| `INCIDENT_ADMIN_API_ENABLED` | `false` | Monta `/api/v1/admin/incidents`. Recusada com `APP_ENV=demo-public`. **Não autentica nada.** |
| `OUTBOX_DISPATCHER_ENABLED` | `false` | Liga o laço do despachante (projeção de Trust). Instância única. |
| `OUTBOX_DISPATCH_INTERVAL_SECONDS` | `5` | Intervalo do laço, de 1 a 3600. |

`scripts/dev.sh` (somente `127.0.0.1`, dados sintéticos) liga as duas primeiras. Valem também `DATABASE_URL`, `RATE_LIMIT_VERIFICATION_PER_MINUTE`, `MAX_REQUEST_BODY_BYTES`, `TRUSTED_PROXY_HOPS` e `CLIENT_IP_HEADER`, descritas em `README.md`.

## 11. Executar localmente

Em `apps/backend` (WSL):

```bash
uv sync --frozen
uv run --env-file ../../.env alembic upgrade head        # aplica 0001 a 0005
INCIDENT_ADMIN_API_ENABLED=true OUTBOX_DISPATCHER_ENABLED=true \
  PYTHONPATH=src:../../packages/trust-core/src uv run uvicorn verity.main:create_app --factory
```

Ou `bash scripts/dev.sh`. Para reverter só as migrations desta entrega: `uv run --env-file ../../.env alembic downgrade 0003_incident_response` (remove a projeção e o trigger terminal; os incidentes ficam). Para reverter também o módulo: `downgrade 0002_trust_watermarks` (apaga os incidentes).

## 12. Validação (executada em 2026-12-02; ver `docs/delivery/validation-run-2026-12-02.md`)

Backend, em `apps/backend`:

```bash
uv run pytest tests/architecture                                  # dependências e migrations
uv run pytest tests/unit/incident_response tests/unit/trust/test_incident_projection.py \
  tests/unit/test_outbox_runner.py tests/unit/test_rate_limit_rules.py tests/unit/test_config.py
uv run pytest tests/integration/test_outbox.py tests/integration/test_outbox_wiring.py \
  tests/integration/test_incident_response_repository.py tests/integration/test_incident_response_api.py \
  tests/integration/test_trust_incident_projection.py tests/integration/test_persistence.py
uv run pytest                                                     # suíte completa
uv run ruff check . ../../packages/trust-core && uv run mypy
```

PostgreSQL: defina `VERITY_TEST_POSTGRES_URL` (por exemplo, com `scripts/test-postgres.sh`) e rode `uv run pytest -m postgres`; `test_postgres.py` confere o esquema, os triggers, as funções e o downgrade. Frontend, em `apps/frontend`: `npm run typecheck` e `npm test`.

Cobertura escrita: criação, validação, transições, `CLOSED` terminal em domínio, repositório, banco e API, concorrência otimista, atomicidade com falha forçada, auditoria, outbox (contrato dos payloads, `event_version` e `aggregate_version`), despachante sem handler, escopo e retry, projeção (duplicata, fora de ordem, lápide, evento antigo após encerramento, evento inválido, atomicidade, reconstrução), migrations (cadeia, head única, lista congelada da `0001`), rate limit, API administrativa desligada por padrão e recusada em `demo-public`.
