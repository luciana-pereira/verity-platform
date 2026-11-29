# ADR-0017: Projeção local de incidentes ativos em Trust & Identity
- Status: Accepted (decisão Q-INT-1, Lote 7)
- Data: 2026-11-28
## Contexto
A revogação emergencial (ADR-0014) exige `incident_id` ativo. Incident Response chama Trust (`RevocationCommands`). Se Trust consultasse Incident Response para validar o incidente, os dois contextos dependeriam um do outro de forma síncrona, violando a regra DR-03 (`docs/architecture/c4.md`). Trust também não pode simplesmente confiar no `incident_id` informado (`docs/domain/trust-identity.md` §10).
## Decisão
- Trust mantém uma projeção local de incidentes ativos (`trust_active_incidents`), alimentada pelos eventos de integração `IncidentDeclared` e `IncidentClosed`, entregues pela outbox (ADR-0015) com consumidor idempotente.
- Trust **não faz chamadas síncronas** a Incident Response.
- A projeção é tratada como potencialmente atrasada. Se o `incident_id` não estiver projetado como ativo, a operação emergencial falha de forma segura com o motivo retentável `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`; nada é revogado pela via emergencial.
- Incident Response repete o pedido com a mesma chave de idempotência, dentro do intervalo de retentativa do pedido de revogação.
- Revogação emergencial sem incidente ativo validado na projeção é sempre rejeitada.
- Monitoramento: contadores de eventos aplicados, rejeições por incidente não projetado, atraso entre `occurred_at` do evento e aplicação na projeção, e falhas do consumidor; falha persistente gera alerta operacional e sinal para Incident Response.
- Recuperação: a projeção pode ser reconstruída a partir da outbox ou de uma reexportação dos eventos de incidentes; a reconstrução é idempotente.
## Alternativas descartadas
- Consulta síncrona de Trust a Incident Response: cria dependência circular.
- Interface de consulta de incidentes no Shared Kernel: leva conceito de domínio ao Shared Kernel.
- Aceitar o `incident_id` sem validação: enfraquece a regra da via emergencial.
## Consequências
- Nova relação no Context Map: Incident Response publica eventos de ciclo de vida do incidente consumidos por Trust (Published Language).
- Uma tabela a mais em Trust e um consumidor idempotente.
- Um incidente recém-declarado pode exigir uma ou mais retentativas antes da revogação emergencial; o tempo dessa espera entra nas métricas do playbook.
- Testes devem cobrir projeção atrasada, incidente encerrado, evento duplicado e reconstrução.
