# ADR-0015: Transactional outbox para eventos críticos
- Status: Accepted (decisão Q-ARCH-6)
- Data: 2026-11-28
## Contexto
`docs/architecture/context-map.md` permite eventos em memória após commit no MVP e pede outbox "quando houver consumidor assíncrono que não possa perder eventos". Incident Response depende de `ChannelRevoked` e `SigningKeyRevoked` para marcar revogações como concluídas (I-IR-04). Um evento perdido entre o commit e o despacho deixaria a ação presa e dependeria apenas de reconciliação manual.
## Decisão
- Eventos críticos são gravados numa tabela de outbox **na mesma transação** que altera o agregado: `RegistryPublished`, `ChannelRevoked`, `SigningKeyRevoked`, `SigningKeyRotated`, `RollbackDetected`.
- Um despachante em processo lê a outbox após o commit e periodicamente, entrega aos assinantes e marca como entregue. A entrega é pelo menos uma vez.
- Consumidores são idempotentes por `event_id` e registram eventos já processados.
- Recomenda-se usar o mesmo mecanismo para os demais eventos, evitando dois caminhos de entrega; a decisão final é tomada na implementação.
- A consulta de reconciliação `RevocationCommands.status` continua disponível como verificação complementar.
- Nenhum broker externo é introduzido (ADR-0001). A outbox usa o mesmo banco SQLite (ADR-0004).
## Consequências
- Duas tabelas adicionais no Shared Kernel (`docs/architecture/data-model.md`).
- Eventos podem ser entregues mais de uma vez; testes devem provar idempotência.
- Eventos podem atrasar até o próximo ciclo do despachante; o intervalo é configurável e documentado na implementação.
- Eventos na outbox seguem as regras de dados mínimos e sem segredos do Context Map.
## Nota — 2026-11-28 (Lote 7, decisões Q-INT-1 e Q-INT-2)
Acrescenta detalhes sem alterar a decisão acima.
- Somente **eventos de integração** com consumidor real passam pela outbox: `RegistryPublished`, `ChannelRevoked`, `SigningKeyRevoked`, `SigningKeyRotated`, `RollbackDetected`, `SecurityFindingRecorded`, `FindingRemediated`, `IncidentDeclared` e `IncidentClosed`.
- `IncidentDeclared` e `IncidentClosed` alimentam a projeção de incidentes ativos de Trust (ADR-0017).
- Os demais fatos do catálogo deixam de ser publicados: viram registros locais de auditoria ou de timeline, ou contadores agregados sem dados individuais (`docs/architecture/context-map.md`, "Classificação de eventos").
- A recomendação anterior de usar a outbox para todos os eventos fica superada por esta classificação.
