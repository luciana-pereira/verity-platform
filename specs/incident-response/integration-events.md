# Contratos de integração: Incident Response → Trust

**Status:** `IMPLEMENTED_PENDING_VALIDATION` no produtor e no consumidor (os testes passaram em 2026-12-02; ver `docs/delivery/validation-run-2026-12-02.md`). Fontes: ADR-0015 (e nota do Lote 7), ADR-0017, `docs/domain/incident-response.md` §9. A distinção entre `aggregate_version` e `event_version` e o estado terminal de `CLOSED` dependem do ADR-0019, que continua `Proposed`.

Os eventos alimentam a projeção local de incidentes ativos em Trust (`specs/incident-response/trust-projection.md`). Trust não consulta Incident Response de forma síncrona e não importa o código dele; a única ligação é este contrato.

## Envelope (Shared Kernel)

O envelope é o `EventEnvelope` de `apps/backend/src/verity/shared/kernel/events.py`:

| Campo | Significado |
|---|---|
| `event_id` | UUID do evento. Identifica a entrega para a idempotência do consumidor (`shared_processed_events`). |
| `event_type` | `IncidentDeclared` ou `IncidentClosed`. Só tipos de integração entram na outbox (CN-32). |
| `event_version` | **Versão do schema do payload.** Hoje `1`. Não é a ordem das mudanças do incidente. |
| `occurred_at` | Instante **do fato** no domínio (declaração ou encerramento), RFC 3339 UTC com microssegundos e `Z`. Não é o instante da gravação na outbox. |
| `correlation_id` | `X-Request-ID` da requisição que originou o fato, quando existe. |
| `payload` | Objeto JSON abaixo. Sem `float` e sem chaves proibidas (`FORBIDDEN_PAYLOAD_KEYS`). |

## `aggregate_version`

- Campo do **payload**, inteiro `>= 1`, igual à versão do agregado Incident (`ir_incidents.version`) no momento do fato.
- A versão nasce em `1` na declaração e sobe em `1` a cada transição de status válida (a mesma versão que sustenta o controle otimista de concorrência).
- É monotônica por `incident_id`. **Lacunas são normais:** só a declaração e o encerramento viram eventos, então as versões intermediárias nunca são publicadas. O consumidor não exige contiguidade; usa a versão apenas para ordenar.
- Reentregas do mesmo evento preservam `event_id` e `aggregate_version`.
- É distinta de `event_version`: `event_version` muda quando o *formato* do evento muda; `aggregate_version` muda a cada mudança do *incidente*.

## `IncidentDeclared` (`event_version` 1)

Publicado na mesma transação que cria o incidente, junto com o registro de auditoria.

| Campo | Tipo | Obrigatório | Semântica |
|---|---|---|---|
| `incident_id` | string, UUID v4 minúsculo | sim | Identifica a ocorrência. |
| `aggregate_version` | inteiro `>= 1` | sim | Sempre `1` na declaração. |
| `declared_at` | string RFC 3339 UTC com fuso | sim | Instante da declaração; igual a `occurred_at` do envelope. |
| `severity` | string `[A-Z][A-Z0-9_]{0,15}` | sim | Código de severidade. Hoje `LOW`, `MEDIUM`, `HIGH` ou `CRITICAL`; o vocabulário final está pendente (ver Pendências). Trust só guarda o código, não o interpreta. |
| `priority`, `category`, `source` | string (códigos) | sim, no produtor | Informativos. **Trust os ignora.** |

Não transporta título, descrição, motivos, dados pessoais nem texto livre.

## `IncidentClosed` (`event_version` 1)

Publicado na mesma transação que grava a transição para `CLOSED`.

| Campo | Tipo | Obrigatório | Semântica |
|---|---|---|---|
| `incident_id` | string, UUID v4 minúsculo | sim | Mesmo identificador da declaração. |
| `aggregate_version` | inteiro `>= 1` | sim | Versão do incidente após o encerramento; maior que a da declaração. |
| `declared_at` | string RFC 3339 UTC | sim | Instante da declaração (permite criar a lápide sem a declaração). |
| `closed_at` | string RFC 3339 UTC | sim | Instante do encerramento; não anterior a `declared_at`; igual a `occurred_at`. |
| `duration_seconds` | inteiro `>= 0` | sim | `closed_at - declared_at`, em segundos inteiros (sem `float`). |

**Resultado do encerramento (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`) não está no contrato.** O domínio atual não tem esse conceito: `RESOLVED` é um status intermediário e o encerramento não tem resultado (ver `implementation-status.md`). Acrescentá-lo depois como campo opcional é compatível com este contrato.

## Regras de compatibilidade

- O consumidor **recusa** `event_version` diferente de `1`, payload que não seja objeto, `incident_id` que não seja UUID v4, `aggregate_version` que não seja inteiro positivo (booleano, texto e decimal são recusados), timestamps sem fuso, `duration_seconds` negativo ou não inteiro e `closed_at` anterior a `declared_at`. Evento recusado **permanece pendente** na outbox, com a tentativa contada e o erro no log; nunca é descartado em silêncio.
- O consumidor **ignora campos desconhecidos**. Acrescentar campos opcionais não muda `event_version`.
- Remover, renomear ou mudar o tipo ou o significado de um campo exige `event_version` novo e um consumidor que aceite as duas versões durante a transição.
- Eventos publicados antes de `aggregate_version` existir (apenas ambientes locais, o módulo ainda não foi publicado) são recusados pelo consumidor; é preciso limpá-los da outbox local.

## Ciclo de vida

- Um `incident_id` identifica uma ocorrência. **`CLOSED` é terminal** (ADR-0019, proposto): nenhuma transição parte dele, o domínio recusa, o repositório não grava e um trigger do banco (`0004_incident_closed_terminal`) impede o UPDATE. Não há `IncidentReopened`.
- Nova ocorrência recebe novo `incident_id`. A relação com a ocorrência anterior seria uma referência explícita; ela **não está modelada** (`PLANNED`, ver Pendências).
- `IncidentClosed` só é publicado quando o `CLOSED` é gravado. Os critérios de encerramento CL-01 a CL-09 **não estão implementados**, então hoje o encerramento não verifica papéis, evidências nem checkpoint (`blocked`).

## Ordenação e idempotência

- Deduplicação: `(consumer, event_id)` em `shared_processed_events`, com `process_once`.
- Ordem lógica: `aggregate_version`, na regra de `trust-projection.md`. A outbox não garante ordem entre eventos (a ordem de despacho é por `occurred_at` e `event_id`, e uma falha reordena as reentregas), então o consumidor converge para o mesmo estado em qualquer ordem.
- `IncidentClosed` antes de `IncidentDeclared` grava uma lápide; a declaração atrasada nunca reativa o incidente.

## Testes de contrato

- Produtor: `apps/backend/tests/integration/test_incident_response_repository.py` (payloads exatos, `event_version` 1, `aggregate_version`, `occurred_at` do fato, atomicidade, ausência de texto livre).
- Consumidor: `apps/backend/tests/unit/trust/test_incident_projection.py` (contrato, rejeições, regras de versão).
- Produtor e consumidor juntos: `apps/backend/tests/integration/test_trust_incident_projection.py` (`test_events_published_by_incident_response_feed_the_projection`).

## Pendências

- Vocabulário de severidade e origem (`SEV1` a `SEV3` na spec, `LOW` a `CRITICAL` no código) e do resultado de encerramento: decisão de negócio.
- Modelo de correlação entre ocorrências (`related_incident_id` ou equivalente): `PLANNED`, sem decisão.
- Política de lacunas além da tolerância descrita aqui: `PLANNED` (ADR-0019 `Proposed`).
