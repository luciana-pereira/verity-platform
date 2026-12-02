# Estado de implementação: Incident Response × Trust

**Atualizado em:** 2026-12-02. Reflete o repositório após a entrega "terminal, `aggregate_version`, outbox segura e projeção em Trust" e a auditoria de 02/12. **Os testes passaram em 2026-12-02** (resultados em `docs/delivery/validation-run-2026-12-02.md`), mas os logs completos ainda não foram arquivados e Ruff e mypy têm apontamentos; por isso nenhuma linha foi promovida a `VALIDATED`. A matriz geral do D-10 (todos os módulos, fontes, testes necessários e prioridades) está em `docs/delivery/d10-completion-matrix.md`; este documento detalha só Incident Response e a integração com Trust.

## Legenda (exatamente uma categoria por linha)

- `IMPLEMENTED_PENDING_VALIDATION`: código identificado; faltam executar e comprovar os testes.
- `PARTIALLY_IMPLEMENTED`: implementação incompleta ou integração ausente.
- `NOT_IMPLEMENTED`: nenhuma implementação encontrada.
- `BLOCKED`: depende de decisão, serviço ou recurso que ainda não existe (indicado em cada linha).
- `VALIDATED`: implementação e testes comprovados por evidência reproduzível (comando, ambiente, commit). Nenhuma linha, hoje.
- `PLANNED`: fora do escopo concluído ou aguardando decisão formal.

Uma decisão `Proposed` (ADR-0019) não está aprovada: a implementação a segue por instrução do responsável pelo produto, e a linha informa isso.

## Entregue e aguardando validação

| Capacidade | Estado | Observação |
|---|---|---|
| `CLOSED` terminal no domínio, no repositório e no banco | `IMPLEMENTED_PENDING_VALIDATION` | Sem `IncidentReopened`; nova ocorrência = novo `incident_id`. Trigger da migration `0004_incident_closed_terminal`. ADR-0019 `Proposed`. |
| `aggregate_version` distinta de `event_version` nos eventos | `IMPLEMENTED_PENDING_VALIDATION` | Contrato em `integration-events.md`. ADR-0019 `Proposed`. |
| `IncidentDeclared` e `IncidentClosed` com `declared_at`, `closed_at`, `duration_seconds` e `aggregate_version` | `IMPLEMENTED_PENDING_VALIDATION` | `occurred_at` é o instante do fato. Sem resultado de encerramento (o domínio não o tem). |
| Agregado, timeline, auditoria e outbox na mesma transação | `IMPLEMENTED_PENDING_VALIDATION` | Testes de falha forçada escritos. |
| Despachante: evento sem handler é falha de entrega (fica pendente, conta tentativa, vai ao log) | `IMPLEMENTED_PENDING_VALIDATION` | `OutboxDispatcher`. |
| Despachante só é construído com handler para cada tipo do escopo | `IMPLEMENTED_PENDING_VALIDATION` | `DispatcherConfigurationError`; outros tipos ficam intocados. |
| Laço periódico da outbox na aplicação | `IMPLEMENTED_PENDING_VALIDATION` | Desligado por padrão (`OUTBOX_DISPATCHER_ENABLED`); instância única. Não ligar em produção antes da validação. |
| Tabela `trust_active_incidents` | `IMPLEMENTED_PENDING_VALIDATION` | Migration `0005_trust_active_incidents`, **não aplicada**. |
| Consumidor da projeção com `process_once` e atomicidade | `IMPLEMENTED_PENDING_VALIDATION` | Consumidor `trust.incident_projection`. |
| Regra de versão, lápide, evento fora de ordem e evento antigo após encerramento | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/incident_projection.py`. |
| Reconstrução idempotente da projeção a partir da outbox | `IMPLEMENTED_PENDING_VALIDATION` | Função, sem rota nem comando. |
| Contador de resultados da projeção | `IMPLEMENTED_PENDING_VALIDATION` | `incident_projection{outcome}`. |
| Migration `0001` sem depender do catálogo de eventos do código | `IMPLEMENTED_PENDING_VALIDATION` | Lista congelada e teste de equivalência; mesmo DDL. |
| Tela de incidentes no frontend | `IMPLEMENTED_PENDING_VALIDATION` | Consome a API administrativa; mostra aviso quando ela está desligada. |
| Testes em PostgreSQL das migrations, da persistência e da projeção | `IMPLEMENTED_PENDING_VALIDATION` | Escritos; exigem `VERITY_TEST_POSTGRES_URL` (`scripts/test-postgres.sh`). |

## Parcial

| Capacidade | Estado | Observação |
|---|---|---|
| Rotas administrativas em `/api/v1/admin/incidents` | `PARTIALLY_IMPLEMENTED` | **Sem autenticação**: só montadas com `INCIDENT_ADMIN_API_ENABLED`, e a aplicação recusa subir em `demo-public` com a opção ligada. A proteção real está em `BLOCKED` (abaixo). |
| Registro de incidente com responsável e autor (FR-IR-01, I-IR-01) | `PARTIALLY_IMPLEMENTED` | Há severidade, origem e horário; não há responsável nem autor (sem identidade). |
| Timeline somente inserção com `actor` por entrada (FR-IR-02) | `PARTIALLY_IMPLEMENTED` | Triggers no banco; o ator existe só na auditoria, e é técnico (`system:incident-response`). |
| Roteiro de 30 minutos (FR-IR-04) | `PARTIALLY_IMPLEMENTED` | Só o desenho em `design.md` §5; falta o roteiro utilizável e o exercício registrado. A meta de 30 minutos é objetivo, não resultado. |

## Bloqueado

| Capacidade | Estado | Dependência |
|---|---|---|
| Autenticação, sessões opacas, CSRF e RBAC (ADR-0011) | `BLOCKED` | Decisões `Q-SEC-1` a `Q-SEC-4` abertas. Nada foi simulado. |
| Proteção real das rotas administrativas | `BLOCKED` | Autenticação e papéis. Até lá a API é só local e sintética. |
| SoD, quórum (3, 4 e 5 pessoas), `AUDIT_CUSTODIAN` e SoD-07 | `BLOCKED` | Ver `sod-and-quorum.md`; identidade e `shared_role_grants` inexistentes. |
| Step-up, MFA e aprovação de segundo `ADMIN` | `BLOCKED` | `Q-SEC-1`, `Q-SEC-2`, P-SEC-03 (de `Q-SEC-4`). |
| Revogação emergencial verificável e revisão posterior | `BLOCKED` | Trust sem publicação, aprovação nem revogação; `P-TR-09` é proposta; `Q-TR-4` e `Q-TR-5` abertas. |
| Encerramento com critérios CL-01 a CL-09 e resultado (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`) | `BLOCKED` | Papéis, evidências, comunicações, checkpoint e decisão sobre o vocabulário. |
| Checkpoint de auditoria assinado (FR-IR-11) | `BLOCKED` | Offline Signer sem perfil de auditoria; `AUDIT_CUSTODIAN` inexistente. |

## Ausente

| Capacidade | Estado | Observação |
|---|---|---|
| Consulta Trust "incidente ativo?" e `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED` | `NOT_IMPLEMENTED` | Depende de `RevocationCommands` (ADR-0014), que não existe. |
| Sinais com dono e decisão (FR-IR-07) | `NOT_IMPLEMENTED` | Sem identidade. |
| Custódia e hash de evidências (FR-IR-09) | `NOT_IMPLEMENTED` | — |
| Tempos reais do playbook (FR-IR-10) | `NOT_IMPLEMENTED` | — |
| `RISK_ACCEPTED` (FR-IR-12) e confirmação de falso alarme (FR-IR-13) | `NOT_IMPLEMENTED` | — |
| Série de latência (lag), alerta de falha persistente e rejeições por incidente não projetado | `NOT_IMPLEMENTED` | `shared_metric_counters` só guarda contagens. |

## Aguardando decisão formal

| Capacidade | Estado | Observação |
|---|---|---|
| Aprovação do ADR-0019 (`aggregate_version` e `CLOSED` terminal) | `PLANNED` | Hoje `Proposed`. |
| Limite de tentativas ou fila de mensagens mortas para evento recusado | `PLANNED` | Hoje o evento fica pendente e é repetido. |
| Referência explícita entre ocorrências (nova ocorrência de um incidente anterior) | `PLANNED` | Sem modelo nem decisão. |
| Vocabulário de severidade e de resultado de encerramento | `PLANNED` | Decisão de negócio (tabela abaixo). |

## Incompatibilidades entre o código e a especificação (exigem decisão de negócio)

Nenhuma foi alterada silenciosamente.

| Tema | Especificação | Código atual |
|---|---|---|
| Severidade | `SEV1`, `SEV2`, `SEV3` (`design.md` §3.1) | `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` |
| Ciclo de vida | `DECLARED → TRIAGED → CONTAINED → RECOVERING → CLOSED` | `OPEN`, `INVESTIGATING`, `CONTAINMENT`, `RESOLVED`, `CLOSED` |
| `RESOLVED` | Resultado de encerramento | Status intermediário que ainda aceita `CLOSED` |
| Resultado do encerramento | `RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM` | Não existe |
| Origem | `USER_REPORT`, `OPERATOR`, `SECURITY_FINDING`, `ROLLBACK_SIGNAL` | Código livre (`^[A-Z][A-Z0-9_]{1,63}$`) |
| Campos | Responsável e autor (FR-IR-01, I-IR-01) | Não existem; há `priority`, `category` e `description`, que a spec não define |
| Timeline | `ir_timeline_entries` com `actor` | `ir_incident_events` sem `actor` |
| Notas pós-encerramento | `CLOSED` aceita só notas (I-IR-08) | Não existem notas; `CLOSED` não aceita nada |
| Rotas | `/api/v1/admin/incidents` com sessão, CSRF e papéis | Prefixo adotado, sem autenticação, opt-in |

## Pendências formais que não bloqueiam as funcionalidades independentes

`Q-SEC-1` a `Q-SEC-4`, `P-TR-09`, `Q-TR-4` e `Q-TR-5` continuam abertas e identificadas. Elas bloqueiam apenas os fluxos listados em "Bloqueado". O verificador, o decodificador, o laboratório e as defesas de base não dependem delas.

## Limitação do MVP

Não descrever o módulo como sistema completo de resposta a incidentes nem como mecanismo operacional de revogação emergencial. O que existe é: registro de incidentes, mudança de status com estado terminal, timeline somente inserção, auditoria, eventos de integração e a projeção local em Trust. Sem autenticação, sem custódia verificável, sem governança efetiva e sem resposta comprovada em 30 minutos.

## Regra de atualização

Atualizar o estado só após localizar a implementação, executar o teste relevante e registrar a evidência reproduzível. Uma linha só vira `VALIDATED` com a execução registrada.
