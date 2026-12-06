# Context Map

## Bounded Contexts

| Contexto | Responsabilidade | Dono dos dados |
|---|---|---|
| Trust & Identity | Canais oficiais, registro assinado, verificação e revogação | Trust & Identity |
| Transaction Intelligence | Decodificação, simulação local e avaliação de risco | Transaction Intelligence |
| Security Assurance | Achados, correções e evidências de laboratório | Security Assurance |
| Incident Response | Incidentes, ações, timeline e playbooks | Incident Response |

## Relações

- Transaction Intelligence consulta uma porta de leitura de contratos/carteiras reconhecidos; não lê tabelas internas de Trust & Identity.
- Incident Response solicita revogação por caso de uso autorizado de Trust & Identity; não altera tabelas diretamente.
- Security Assurance publica eventos de achados e remediações; Incident Response pode correlacionar um achado com incidente.
- Lina recebe um DTO de explicação composto por `reason_codes` e estado de domínio. Ela não consulta banco nem decide risco.

## Eventos de domínio

`RegistryPublished`, `ChannelRevoked`, `VerificationCompleted`, `TransactionAnalyzed`, `SecurityFindingRecorded`, `FindingRemediated`, `IncidentDeclared`, `IncidentActionRecorded`.

Eventos são fatos já ocorridos. Não incluir segredos, tokens, chaves privadas, conteúdo integral de mensagens ou PII desnecessária. Para o MVP, eventos podem ser publicados internamente após commit. Adotar transactional outbox quando houver consumidor assíncrono que não possa perder eventos.

## Regras de integração

- Contratos entre contextos são DTOs versionados, não modelos ORM compartilhados.
- Chamadas síncronas para decisões que precisam de resposta imediata.
- Eventos para notificação e atualização de projeções.
- Nunca permitir que um contexto escreva diretamente no armazenamento de outro.

---
## Relacionamentos entre contextos (Lote 1, planned)
Modelos de domínio detalhados: `docs/domain/trust-identity.md`, `docs/domain/transaction-intelligence.md`, `docs/domain/security-assurance.md`, `docs/domain/incident-response.md`.

```mermaid
flowchart LR
  subgraph VERITY[VERITY - Modular Monolith]
    TI[Trust & Identity]
    TX[Transaction Intelligence]
    SA[Security Assurance]
    IR[Incident Response]
    SK[[Shared Kernel mínimo]]
    LINA[Lina - apresentação]
  end
  EXT[Navegador e verificadores externos]
  ANVIL[(Anvil local 31337)]
  LAB[(Laboratório da equipe - Juice Shop isolado)]

  TI -- "OHS + Published Language: registro assinado" --> EXT
  TI -- "U: Customer/Supplier: RecognitionQuery" --> TX
  TI -- "U: Customer/Supplier: RevocationCommands + eventos" --> IR
  SA -- "Published Language: eventos de achado" --> IR
  IR -- "Published Language: IncidentDeclared, IncidentClosed (ADR-0017)" --> TI
  ANVIL -- "ACL: EvmNodePort" --> TX
  LAB -- "ACL: LabResultImporterPort" --> SA
  TI & TX & SA & IR -.->|"DTO de explicação (reason_codes)"| LINA
  TI & TX & SA & IR --- SK
```

| Upstream | Downstream | Padrão | Contrato | Justificativa |
|---|---|---|---|---|
| Trust & Identity | Navegador e verificadores externos | Open Host Service + Published Language | Documento de registro assinado e âncoras de confiança, versionados por `schema_version` (ADR-0003, ADR-0010) | Consumidores fora da VERITY precisam verificar de forma independente. O formato é público, estável e documentado com vetores de teste. |
| Trust & Identity | Transaction Intelligence | Customer/Supplier, com ACL no downstream | `RecognitionQuery` somente leitura (DTO `recognition-query-v1`: rede, estado ADR-0009, motivo, versão do registro, horário e, só com `RECOGNIZED`, o rótulo assinado) | Transaction Intelligence precisa saber se spender, operador ou contrato são reconhecidos e define o que precisa; Trust fornece. A ACL converte para `KNOWN`, `UNKNOWN`, `REVOKED`, `UNAVAILABLE`, porque `RECOGNIZED` é termo de verificação de canal e não de risco, e porque `UNABLE_TO_CONFIRM` precisa virar `UNAVAILABLE` sem ser lido como desconhecido. Fonte única: entradas `WALLET` do registro assinado (Q-TX-5). A consulta existe em Trust desde 2026-12-06 (`trust/application/recognition.py`); a `RecognitionPort` e a ACL de Transaction Intelligence (`transaction_intelligence/application/recognition.py`) estão ligadas em `main.py` desde 2026-12-06 e alimentam R-TX-005 a R-TX-007 (`RuleSet` 1.1.0). |
| Trust & Identity | Incident Response | Customer/Supplier, sem ACL | `RevocationCommands` (casos de uso UC-TR-04, UC-TR-06) e eventos `ChannelRevoked`, `SigningKeyRevoked` | Incident Response precisa revogar durante o playbook; Trust mantém as invariantes e a autorização própria. Os termos de revogação são iguais nos dois lados, então uma ACL não traduziria nada. |
| Security Assurance | Incident Response | Published Language (eventos internos versionados) | `SecurityFindingRecorded`, `FindingRemediated` | Relação apenas informativa e assíncrona. Security Assurance não depende do downstream, então Customer/Supplier não se aplica. |
| Anvil local | Transaction Intelligence | Anti-Corruption Layer | `EvmNodePort` | Sistema externo com modelo JSON-RPC. A ACL converte tipos EVM em Value Objects, aplica allowlist de endpoint e chain ID e impede que conceitos do nó vazem para o domínio. |
| Laboratório da equipe (Juice Shop isolado) | Security Assurance | Anti-Corruption Layer | `LabResultImporterPort` | Sistema de terceiros, não confiável, executado pela própria equipe (Edital Versão 2, item 4.5); hoje os achados entram como documentos Markdown, não por importador. A ACL isola o domínio e é o único ponto de entrada de resultados do laboratório. |
| Incident Response | Trust & Identity | Published Language (eventos de integração versionados), acrescentada no Lote 7 | `IncidentDeclared`, `IncidentClosed`, consumidos pela projeção `trust_active_incidents` | Trust precisa validar o incidente ativo na revogação emergencial sem chamar Incident Response de forma síncrona (ADR-0017, Q-INT-1). A dependência é só no schema do evento; não há ciclo de chamadas. |

### Shared Kernel
Aplicado de forma restrita, porque a equipe é única e o monólito compartilha processo. Contém apenas primitivas sem regra de negócio de nenhum contexto:
- `ClockPort`, geração de identificadores e `request_id`/correlation ID;
- `AuditPort` e o envelope do registro de auditoria encadeada (ADR-0012);
- `CanonicalizerPort` (JCS, ADR-0010) e `SignatureVerifierPort` (Ed25519), usados por Trust e pelo futuro registro de contratos reconhecidos (blueprint §6);
- `Principal` autenticado e o catálogo de papéis abaixo;
- envelope de evento de domínio (`event_id`, `type`, `version`, `occurred_at`, `correlation_id`).

Não entram no Shared Kernel entidades, agregados, estados de verificação, níveis de risco ou modelos ORM. Mudanças no Shared Kernel exigem revisão de quem mantém os contextos afetados.

### Padrões avaliados e não usados
- **Conformist:** nenhum contexto aceita o modelo de outro sem controle; onde não há ACL, é porque o vocabulário já coincide (Trust → Incident Response).
- **Partnership:** não há dois contextos que precisem evoluir juntos de forma coordenada além do que Customer/Supplier já cobre.
- **Separate Ways:** Transaction Intelligence e Incident Response não se integram no MVP; isso é ausência de relação, não um padrão aplicado.

## Catálogo de papéis (planned)
Usado pelas regras de autorização dos quatro contextos. Toda checagem é feita no backend (blueprint §9).

| Papel | Escopo |
|---|---|
| Investidor (anônimo) | Verificar identificadores, analisar transações sintéticas, ler evidências públicas |
| `OPERATOR` | Preparar alterações do registro |
| `PUBLISHER` | Publicar registro e revogar entradas |
| `KEY_CUSTODIAN` | Rotacionar e revogar chaves de assinatura |
| `INCIDENT_RESPONDER` | Declarar incidente, registrar ações, evidências e comunicações |
| `INCIDENT_COMMANDER` | Coordenar incidente, atribuir papéis, pedir revogação, encerrar |
| `SECURITY_ANALYST` | Registrar achados, evidências, correções, regressões e status de controles; publicar `RuleSet` |
| `AUDITOR` | Leitura completa de auditoria e registros administrativos, sem escrita |
| `AUDIT_CUSTODIAN` | Somente submeter assinaturas de checkpoint de auditoria feitas no Offline Signer com perfil de auditoria; não acumulável com `KEY_CUSTODIAN` nem `ADMIN`, restrição validada no backend (Lote 7, Q-SEC-5, ADR-0012) |
| `ADMIN` | Atribuir papéis e registrar autorização do laboratório; não acumula os demais papéis automaticamente |

## Catálogo de eventos (complementa a lista acima)
Eventos adicionais identificados no Lote 1, além dos oito originais:
- Trust & Identity: `SigningKeyRotated`, `SigningKeyRevoked`, `RollbackDetected`.
- Transaction Intelligence: `RuleSetPublished`.
- Security Assurance: `LabAuthorizationRecorded`, `FindingVerified`, `SecurityControlStatusChanged`.
- Incident Response: `IncidentRoleAssigned`, `RevocationRequested`, `IncidentEscalated`, `CommunicationRecorded`, `IncidentClosed`.

Dados mínimos de cada evento estão na seção "Domain Events" de cada documento em `docs/domain/`.

## Classificação de eventos (Lote 7, decisão Q-INT-2)
Os nomes do catálogo continuam valendo como vocabulário. O que muda é como cada fato é tratado:

| Classe | Eventos | Tratamento | Consumidores |
|---|---|---|---|
| Integração (outbox, ADR-0015) | `RegistryPublished`, `ChannelRevoked`, `SigningKeyRevoked`, `SigningKeyRotated`, `RollbackDetected`, `SecurityFindingRecorded`, `FindingRemediated`, `IncidentDeclared`, `IncidentClosed` | Publicados entre contextos, entrega pelo menos uma vez, consumidores idempotentes por `event_id` | Trust (cache e projeção de incidentes), Incident Response (confirmação de revogação, sinais, correlação) |
| Contador agregado | `VerificationCompleted`, `TransactionAnalyzed` | Somente contagem por estado, motivo e dia; nenhum registro individual nem identificador consultado | Métricas (QA-OB-03) |
| Registro local de auditoria | `RuleSetPublished`, `LabAuthorizationRecorded`, `FindingVerified`, `SecurityControlStatusChanged` | Tipo de ação na auditoria encadeada do próprio contexto; a projeção pública de evidências (CQ-02) é atualizada na mesma transação | Nenhum fora do contexto |
| Registro local de timeline | `IncidentRoleAssigned`, `IncidentActionRecorded`, `RevocationRequested`, `IncidentEscalated`, `CommunicationRecorded` | Tipo de entrada na timeline do incidente (append-only) e na auditoria | Nenhum fora do contexto |

Um fato local só vira evento de integração quando surgir consumidor real, com atualização deste catálogo e do ADR-0015.
