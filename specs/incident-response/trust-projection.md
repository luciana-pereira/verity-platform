# Projeção de incidentes ativos em Trust

**Status:** projeção, consumidor, reconstrução e métricas `IMPLEMENTED_PENDING_VALIDATION` (testes aprovados em 2026-12-02; ver `docs/delivery/validation-run-2026-12-02.md`). A **via emergencial** (`RevocationCommands`, `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`) é `NOT_IMPLEMENTED`: a projeção é só o pré-requisito. Base: ADR-0015, ADR-0017 e ADR-0019 (`Accepted` em 2026-12-04).

## Objetivo

Trust mantém uma projeção local, alimentada por `IncidentDeclared` e `IncidentClosed` pela outbox. Nenhuma chamada síncrona a Incident Response, nenhum import entre os dois contextos (teste de arquitetura em `test_dependency_rules.py`). Contrato dos eventos: `integration-events.md`.

## Tabela `trust_active_incidents` (migration `0005_trust_active_incidents`)

| Coluna | Tipo | Semântica |
|---|---|---|
| `incident_id` | texto(36), chave primária | UUID v4 do incidente. |
| `severity` | texto(16), nulo | Código recebido na declaração. Nulo só na lápide. |
| `declared_at` | texto(40) | RFC 3339 UTC. |
| `closed_at` | texto(40), nulo | Nulo = ativo. Preenchido = encerrado (terminal). |
| `applied_at` | texto(40) | Quando Trust aplicou o último evento. |
| `last_event_id` | texto(36) | Último evento aplicado (rastreabilidade; também é o token de concorrência da escrita). Não substitui `shared_processed_events`. |
| `last_aggregate_version` | inteiro `>= 1` | Maior versão do agregado aplicada. |

Constraints: versão positiva; linha ativa exige `severity`. Índice em `closed_at`. Só o consumidor escreve nela (CN-30; teste `test_the_incident_projection_is_written_only_by_its_consumer`).

## Regras de aplicação (domínio de Trust: `trust/domain/incident_projection.py`)

| Situação | Resultado |
|---|---|
| `IncidentDeclared`, incidente desconhecido | Cria linha ativa. `APPLIED`. |
| `IncidentDeclared`, linha ativa existente | Ignora (duplicata lógica ou atrasada). `IGNORED_STALE`. |
| `IncidentDeclared`, linha encerrada sem `severity` (lápide) | Só completa `severity`. Continua encerrada. `METADATA_COMPLETED`. |
| `IncidentDeclared`, linha encerrada completa | Ignora; nunca reativa. `IGNORED_AFTER_CLOSE`. |
| `IncidentClosed`, incidente desconhecido | Grava lápide encerrada, sem `severity`. `APPLIED`. |
| `IncidentClosed`, linha ativa com `aggregate_version` maior | Encerra. `APPLIED`. |
| `IncidentClosed`, linha ativa com versão menor ou igual | Ignora. `IGNORED_STALE`. |
| `IncidentClosed`, linha já encerrada | Ignora. `IGNORED_AFTER_CLOSE`. |
| Evento fora do contrato | Não aplica, não grava, **permanece pendente**. |

Lacunas de versão são aceitas. A regra converge para o mesmo estado em qualquer ordem de chegada.

## Consumidor

- Nome do consumidor em `shared_processed_events`: `trust.incident_projection` (`CONSUMER_NAME`). Mudar o nome reaplica todos os eventos, o que é seguro porque a regra é idempotente por versão, mas deve ser deliberado.
- Handlers (um por tipo) em `trust/infrastructure/incident_events.py`, executados pelo `OutboxDispatcher` na sessão dele, usando o `process_once` existente.
- Camadas: parse e regras no domínio, caso de uso `ProjectIncidentLifecycle` na aplicação (porta `ActiveIncidentStore`), repositório SQL e handlers na infraestrutura.

## Atomicidade e idempotência

Na mesma transação, e tudo ou nada: a escrita na projeção, a linha de `shared_processed_events`, o contador `incident_projection` e a marca `dispatched_at` da outbox. Falha em qualquer ponto desfaz o conjunto e o evento é reentregue.

- Reentrega do mesmo `event_id`: `process_once` pula a aplicação; o evento é marcado como entregue.
- Duplicata lógica com `event_id` novo: a regra de versão ignora.
- Dois consumidores concorrentes: a inserção colide na chave primária e a atualização é condicionada a `last_event_id`; quem perde recebe `ProjectionConflictError`, a transação é desfeita e a entrega é repetida.

## Despachante (`OutboxDispatcher`) e inicialização segura

- Tipo de evento **sem handler registrado** é falha de entrega: o evento continua pendente, `attempts` sobe e o erro vai ao log. Nunca é marcado como entregue.
- `scope` limita o despachante a certos tipos. Cada tipo do escopo precisa ter handler na construção, senão `DispatcherConfigurationError`: o despachante não existe sem todos os handlers obrigatórios. Eventos de outros tipos (por exemplo `RollbackDetected`, sem consumidor hoje) ficam pendentes e intocados.
- O laço periódico (`OutboxRunner`, uma thread) só sobe com `OUTBOX_DISPATCHER_ENABLED=true`. **Desligado por padrão**: a projeção ainda não tem leitor (a via emergencial é `NOT_IMPLEMENTED` e `BLOCKED`), e ligar depois processa o acúmulo sem problema, pela regra de versão. Instância única.
- Evento recusado por violar o contrato fica pendente e é repetido a cada ciclo, com erro no log, até alguém corrigir o produtor ou o dado. **Não há limite de tentativas nem fila de mensagens mortas** (`PLANNED`, sem decisão); a escolha foi não descartar nada.

## Reconstrução

`rebuild_active_incidents(sessions, clock, reset=False)` reaplica à projeção todos os eventos de incidente guardados na outbox, em uma transação, sem tocar em `shared_processed_events` nem em `dispatched_at`. É idempotente. Com `reset=True` esvazia a projeção antes (dado derivado, de Trust). Evento fora do contrato é contado (`invalid`), registrado no log e pulado. **Não há rota HTTP nem comando**: é uma função para uso operacional, e depende de a outbox manter as linhas (hoje nada as apaga).

## Observabilidade

- Contador `incident_projection{outcome}` em `shared_metric_counters`, na mesma transação: `APPLIED`, `METADATA_COMPLETED`, `IGNORED_STALE`, `IGNORED_AFTER_CLOSE`.
- Log estruturado por evento aplicado, com `lag_seconds` (aplicação menos `occurred_at`; também reflete diferença de relógio).
- Falhas: log de erro e `attempts` crescente na outbox. O contador não registra falhas (a transação é desfeita). **Latência (lag) como série, alertas por falha persistente e métrica de rejeição por incidente não projetado são `NOT_IMPLEMENTED`**: `shared_metric_counters` só guarda contagens.

## Operação emergencial (`NOT_IMPLEMENTED`, `BLOCKED`)

A consulta "incidente ativo?" e o motivo `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED` dependem de `RevocationCommands`, da aprovação do ADR-0014, de autenticação e de papéis, que não existem. A projeção é pré-requisito; não implementa revogação, execução, confirmação independente nem revisão posterior.

## Testes (escritos, não executados)

`test_incident_projection.py` (unidade), `test_trust_incident_projection.py` (integração, SQLite e PostgreSQL), `test_outbox.py`, `test_outbox_wiring.py`, `test_migrations.py`, `test_dependency_rules.py`.
