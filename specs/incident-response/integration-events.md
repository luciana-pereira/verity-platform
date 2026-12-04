# Contratos de integração: Incident Response → Trust

**Status:** `IMPLEMENTED_PENDING_VALIDATION` no produtor e no consumidor (os testes passaram em 2026-12-02; ver `docs/delivery/validation-run-2026-12-02.md`). Fontes: ADR-0015 (e nota do Lote 7), ADR-0017, `docs/domain/incident-response.md` §9. A distinção entre `aggregate_version` e `event_version` e o estado terminal de `CLOSED` seguem o ADR-0019, `Accepted` em 2026-12-04. Em 2026-12-04 os testes de contrato, da projeção e das migrations passaram em SQLite e em PostgreSQL 17 (`implementation-status.md`).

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
| `severity` | string `[A-Z][A-Z0-9_]{0,15}` | sim | Código de severidade. `LOW`, `MEDIUM`, `HIGH` ou `CRITICAL`, vocabulário canônico desde 2026-12-04 (ADR-0019, D-IR-4). Trust só guarda o código, não o interpreta. |
| `priority`, `category`, `source` | string (códigos) | sim, no produtor | Informativos. **Trust os ignora.** |

Não transporta título, descrição, motivos, dados pessoais nem texto livre. Também não transporta `related_incident_id` (vínculo com ocorrência anterior): o campo existe só na API administrativa e no banco de Incident Response.

## `IncidentClosed` (`event_version` 1)

Publicado na mesma transação que grava a transição para `CLOSED`.

| Campo | Tipo | Obrigatório | Semântica |
|---|---|---|---|
| `incident_id` | string, UUID v4 minúsculo | sim | Mesmo identificador da declaração. |
| `aggregate_version` | inteiro `>= 1` | sim | Versão do incidente após o encerramento; maior que a da declaração. |
| `declared_at` | string RFC 3339 UTC | sim | Instante da declaração (permite criar a lápide sem a declaração). |
| `closed_at` | string RFC 3339 UTC | sim | Instante do encerramento; não anterior a `declared_at`; igual a `occurred_at`. |
| `duration_seconds` | inteiro `>= 0` | sim | `closed_at - declared_at`, em segundos inteiros (sem `float`). |

**Resultado do encerramento (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`) não está no contrato.** O vocabulário foi aprovado em 2026-12-04 (D-IR-5), mas o domínio ainda não determina o resultado: `RESOLVED` é um status intermediário e o encerramento não tem resultado. Antes de transportar `closure_outcome` é preciso: o resultado existir no domínio; definir o contrato, inclusive o que um consumidor que ignora o campo deixa de saber; e comprovar a compatibilidade entre produtor e consumidor. O teste `test_unknown_optional_fields_are_ignored_and_do_not_change_the_projection` mostra que o consumidor atual aceita e ignora o campo com `event_version` 1; isso prova só a aceitação sintática e não basta para declarar a mudança retrocompatível. Se o significado do encerramento mudar para o consumidor, o evento passa a `event_version` 2.

## Regras de compatibilidade

- O consumidor **recusa** `event_version` diferente de `1`, payload que não seja objeto, `incident_id` que não seja UUID v4, `aggregate_version` que não seja inteiro positivo (booleano, texto e decimal são recusados), timestamps sem fuso, `duration_seconds` negativo ou não inteiro e `closed_at` anterior a `declared_at`. Evento recusado **permanece pendente** na outbox, com a tentativa contada e o erro no log; nunca é descartado em silêncio.
- O consumidor **ignora campos desconhecidos** (testado). Um campo opcional novo só mantém `event_version` quando a compatibilidade de significado é analisada e testada; não é presumida.
- Remover, renomear ou mudar o tipo ou o significado de um campo exige `event_version` novo e um consumidor que aceite as duas versões durante a transição.
- Eventos publicados antes de `aggregate_version` existir (apenas ambientes locais, o módulo ainda não foi publicado) são recusados pelo consumidor; é preciso limpá-los da outbox local.

## Ciclo de vida

- Um `incident_id` identifica uma ocorrência. **`CLOSED` é terminal** (ADR-0019, aceito): nenhuma transição parte dele, o domínio recusa, o repositório não grava e um trigger do banco (`0004_incident_closed_terminal`) impede o UPDATE. Não há `IncidentReopened`.
- Nova ocorrência recebe novo `incident_id`. A relação com a ocorrência anterior é a referência opcional `related_incident_id` (migration `0007_incident_related_ref`): o alvo precisa existir, ser outro e estar `CLOSED`, a referência é imutável e o original não muda nem gera evento. Ela não entra nos eventos de integração.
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

- Severidade: decidida (`LOW` a `CRITICAL`). `design.md` §3.1 ainda usa `SEV1` a `SEV3`; a correspondência depende de decisão de negócio. Vocabulário de origem: decisão de negócio em aberto.
- Transporte de `closure_outcome`: `BLOCKED` até o domínio determinar o resultado (D-IR-5).
- Política de lacunas: decidida no ADR-0019 (lacunas aceitas, versão só ordena).
