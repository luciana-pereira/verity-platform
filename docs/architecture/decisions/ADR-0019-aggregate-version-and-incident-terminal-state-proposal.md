# ADR-0019 — Versionamento do agregado Incident e estado terminal
**Status:** Accepted  
**Data:** 2026-12-01 (proposta); aprovado em 2026-12-04 pelo responsável pelo produto  
**Histórico de status:** `Proposed` (2026-12-01) → `Accepted` (2026-12-04). O texto original da proposta foi mantido abaixo; as definições complementares da aprovação estão na seção "Aprovação (2026-12-04)".  
**Relacionados:** ADR-0015, ADR-0017, I-IR-08, Q-IR-1..7, Q-DM-3.
## Contexto
O envelope contém versão do contrato/schema (`event_version`), que não representa a ordem das mudanças do agregado. A projeção Trust precisa tratar reentregas e eventos fora de ordem. O diagnóstico também identificou que o código permitia `CLOSED → INVESTIGATING`, em divergência com I-IR-08.
## Decisão proposta
### 1. Versionamento
Introduzir `aggregate_version`, distinto de `event_version`.
- Inteiro positivo e monotônico por `incident_id`.
- Incrementado em mudanças do agregado que gerem evento de integração.
- Preservado em reentregas do mesmo evento.
- Usado pela projeção para rejeitar/ignorar estado obsoleto.
A localização no envelope ou payload, política de lacunas e compatibilidade retroativa devem ser definidas antes da implementação.
### 2. Estado terminal
`CLOSED` é terminal para o `incident_id`. Admite notas/revisões pós-incidente sem reativação. Nova ocorrência recebe novo `incident_id`; eventual vínculo será referência/correlação explícita. Não introduzir `IncidentReopened` para o mesmo identificador.
### 3. Efeito em Trust
A projeção preserva o estado terminal. `IncidentDeclared` antigo não pode reativar incidente encerrado. Consumidor deduplica por `event_id` e aplica ordenação lógica por `aggregate_version`, se aprovada. `last_event_id` não substitui `shared_processed_events`.
## Alternativas
1. Reabrir o mesmo agregado e emitir novo `IncidentDeclared`: rejeitada por conflitar com I-IR-08.
2. Criar `IncidentReopened`: rejeitada para este escopo pelo mesmo motivo.
3. Não transportar versão do agregado: não recomendada por deixar a projeção sem sequência lógica robusta.
## Consequências
Produtor atribui versões consistentes; Trust persiste última versão; testes cobrem duplicatas, fora de ordem, lacunas e fechamento antes de declaração. ADR-0017 permanece inalterado.
## Detalhamento adotado na implementação (acrescentado; o status continua Proposed)
Estes pontos fecham as pendências da proposta original. Valem somente depois da aprovação deste ADR; até lá, a implementação os segue por instrução do responsável pelo produto.
- **Localização:** `aggregate_version` fica no **payload** (não no envelope compartilhado), porque é um conceito do agregado de Incident Response e o Shared Kernel não leva conceitos de domínio. O envelope e o CHECK da outbox não mudam. `event_version` continua sendo a versão do schema do payload.
- **Valor:** a versão persistida do agregado (`ir_incidents.version`), que já sustentava o controle otimista de concorrência. Nasce em `1` e sobe em `1` a cada transição válida.
- **Lacunas:** aceitas. Só a declaração e o encerramento viram eventos, então as versões intermediárias não são publicadas. O consumidor usa a versão para ordenar, nunca exige contiguidade e não faz buscas por versões ausentes.
- **Compatibilidade:** o campo é novo e obrigatório nos dois eventos. Eventos publicados antes dele (só existem em ambientes locais, o módulo não foi publicado) são recusados pelo consumidor e permanecem pendentes. Acrescentar campos opcionais não muda `event_version`; qualquer mudança incompatível exige `event_version` novo.
- **Estado terminal no banco:** além do domínio e do repositório, o trigger `ir_incidents_closed_is_terminal` (migration `0004_incident_closed_terminal`) recusa qualquer UPDATE de linha cujo status atual seja `CLOSED`.
- **Lápide em Trust:** `IncidentClosed` recebido antes de `IncidentDeclared` grava uma linha encerrada sem `severity`; a declaração atrasada só completa a severidade e nunca reativa o incidente.
- **Alinhamento com Q-DM-3:** a ordenação por `occurred_at` e sequência continua válida para a outbox; a ordem lógica por incidente é a versão do agregado.
- **Efeito colateral aceito:** `IncidentClosed` não carrega o resultado do encerramento (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`) porque o domínio atual não o tem. A decisão sobre o vocabulário fica aberta (`specs/incident-response/implementation-status.md`).
## Pendências antes de aceitar
- Aprovação explícita do responsável pelo produto e registro no `docs/architecture/decision-register.md`.
- Execução bem-sucedida dos testes de contrato, de arquitetura e de integração em SQLite e PostgreSQL (nenhum foi executado na entrega que implementou este desenho).
- Decisão sobre o vocabulário de severidade e de resultado de encerramento, e sobre o vínculo explícito entre ocorrências.
**Proposto; aguarda revisão e aprovação explícita.** (Texto original de 2026-12-01; a situação dessas pendências está na seção seguinte.)
## Aprovação (2026-12-04)
O responsável pelo produto aprovou este ADR em 2026-12-04. Os itens 1 a 3 e o "Detalhamento adotado na implementação" passam a valer como decisão. Situação das pendências originais:
- **Aprovação e registro:** feitos; ver D-IR-1 a D-IR-4 em `docs/architecture/decision-register.md`.
- **Testes:** executados em 2026-12-04, em SQLite e em PostgreSQL 17 (container descartável de `scripts/test-postgres.sh`), restritos a Incident Response, à projeção em Trust, às migrations e à arquitetura. Escopo e resultados em `specs/incident-response/implementation-status.md`.
- **Vocabulário e vínculo:** decididos como abaixo.

### Definições complementares
- **Severidade:** o vocabulário canônico é `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`, o mesmo do domínio (`IncidentSeverity`) e do payload de `IncidentDeclared`. Trust guarda o código sem interpretá-lo, então a escolha não muda a projeção. Não se criam valores paralelos. `SEV1`–`SEV3` de `specs/incident-response/design.md` §3.1 e `docs/domain/incident-response.md` deixam de ser o vocabulário do sistema; a correspondência entre os critérios descritos ali (três níveis) e os quatro níveis depende de decisão de negócio, porque nenhum requisito define critérios para `LOW`–`CRITICAL`. Até essa decisão, os documentos não são reescritos e nenhuma equivalência é presumida.
- **Resultado do encerramento:** `RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK` e `FALSE_ALARM` estão aprovados como vocabulário conceitual. **Nenhum é produzido nem transportado hoje.** O domínio não sabe determinar o resultado: `RESOLVED` ainda é um status intermediário, e `RISK_ACCEPTED` e a confirmação de falso alarme não existem. Levar `closure_outcome` em `IncidentClosed` depende de:
  1. o domínio ter o resultado como dado próprio, sem inferi-lo do status;
  2. definir o contrato, incluindo o que um consumidor que ignora o campo deixa de saber;
  3. comprovar a compatibilidade entre produtor e consumidor.

  O consumidor atual ignora campos desconhecidos com `event_version` 1 (há teste para isso). Esse teste prova só a aceitação sintática; não basta para concluir que acrescentar o campo é retrocompatível. Se o significado do encerramento mudar para quem consome, o evento exige `event_version` novo, e essa mudança não é feita em silêncio.
- **Vínculo entre ocorrências:** `related_incident_id` é uma referência opcional da nova ocorrência a um incidente anterior **já encerrado**. A referência não reabre nem altera o original; o trigger de `0004_incident_closed_terminal` continua recusando qualquer UPDATE de linha `CLOSED`. Implementado na migration `0007_incident_related_ref`, no domínio, no caso de uso, no repositório e na API administrativa. Validações:
  - o identificador precisa ser um UUID válido e diferente do próprio incidente;
  - o alvo precisa existir e estar `CLOSED` (caso de uso, repositório e trigger de inserção);
  - a referência é imutável (trigger de atualização).

  Como o alvo já precisa estar encerrado e a referência nunca muda, não há autorreferência nem ciclo possível. A recusa usa uma mensagem única, que não revela se o incidente referenciado existe. O campo **não** entra nos payloads de `IncidentDeclared` e `IncidentClosed` (Trust não precisa dele).
- **Nome do arquivo:** continua com o sufixo `-proposal` para não quebrar as referências existentes.
