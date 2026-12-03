# Modelo de dados — VERITY

- Status: **planned**. Nenhuma tabela, migration ou banco existe ainda.
- Referências: `docs/domain/*.md` (agregados e invariantes), ADR-0004, ADR-0010, ADR-0011, ADR-0012, `docs/architecture/c4.md` (CQ-01, CQ-02), `docs/architecture/context-map.md`.
- Este documento é lógico. Tipos físicos, índices finais e migrations são definidos na implementação de cada fatia.

## 1. Princípios
- **DM-01:** cada tabela pertence a um único contexto, indicado pelo prefixo: `trust_`, `tx_`, `sa_`, `ir_`, `shared_`. Nenhum contexto lê ou escreve tabelas de outro (`context-map.md`).
- **DM-02:** não há chave estrangeira entre tabelas de contextos diferentes. Referências cruzadas guardam apenas o identificador (por exemplo, `ir_actions.external_ref` guarda `entry_id`).
- **DM-03:** registros que representam fatos (documentos publicados, auditoria, timeline, evidências, versões de regras) são somente inserção.
- **DM-04:** valores monetários e de token são inteiros de até 256 bits, guardados como texto decimal para não perder precisão. Nunca `REAL`/`float`.
- **DM-05:** timestamps em UTC, formato RFC 3339 com `Z`.
- **DM-06:** identificadores de entidade são UUID aleatórios gerados pela aplicação; o formato exato (v4 ou v7) é decidido na implementação. Sequências de domínio (`sequence` do registro e da auditoria) são inteiros.
- **DM-07:** nenhum dado é guardado sem finalidade descrita na tabela de retenção (§6).

## 2. Tecnologia de persistência e justificativa
A decisão já existe no ADR-0004 (SQLite no MVP; PostgreSQL como evolução). Este modelo acrescenta:

| Decisão | Justificativa | Alternativa descartada |
|---|---|---|
| Um único arquivo de banco para os quatro contextos (decisão Q-ARCH-5) | Cada ação administrativa precisa gravar o agregado e o registro de auditoria na mesma transação (ADR-0012). Com arquivos separados, essa atomicidade se perde | Um arquivo por contexto: isola fisicamente, mas obriga a coordenar transações entre arquivos |
| Isolamento por prefixo e teste de arquitetura | SQLite não tem schemas nem permissões por tabela; o isolamento é garantido no código (DR-03 em `c4.md`) | Usuários de banco por contexto: não existe em SQLite |
| Evidências fora do banco | Artefatos podem ser grandes; o banco guarda só hash, metadados e localização | Blobs no banco: aumenta o arquivo e o tempo de backup |
| Modelo portável para PostgreSQL | Evitar recursos exclusivos do SQLite; no PostgreSQL, cada prefixo vira um schema | — |

## 3. Diagramas por contexto

### Trust & Identity
```mermaid
erDiagram
  trust_registries ||--o{ trust_registry_entries : contem
  trust_registries ||--o{ trust_publication_requests : prepara
  trust_publication_requests ||--o| trust_emergency_reviews : "revisão posterior"
  trust_registries ||--o{ trust_published_documents : publica
  trust_signing_keys ||--o{ trust_published_documents : assina
  trust_signing_keys ||--o{ trust_key_transitions : "transição de"
  trust_published_documents ||--o{ trust_verification_index : "projeta (CQ-01)"
  trust_registries ||--|| trust_verifier_state : "marca d'água"
  trust_publication_requests }o--o| trust_active_incidents : "valida via emergencial"

  trust_registries {
    text registry_id PK
    int last_published_sequence
  }
  trust_registry_entries {
    uuid entry_id PK
    text registry_id FK
    text channel_type
    text normalized_value
    text status
    text not_before
    text expires_at
    text display_label
    text bound_channels_json
  }
  trust_publication_requests {
    uuid request_id PK
    text status
    uuid author_id
    uuid approver_id
    text approved_content_hash
    text approval_expires_at
    bool is_emergency
    uuid incident_id
  }
  trust_emergency_reviews {
    uuid review_id PK
    uuid request_id FK
    uuid reviewer_id
    text due_at
    text outcome
  }
  trust_published_documents {
    text registry_id PK
    int sequence PK
    text key_id FK
    blob canonical_bytes
    blob signature
    text document_hash
    text issued_at
    text not_before
    text expires_at
  }
  trust_signing_keys {
    text key_id PK
    blob public_key
    text status
    text valid_from
    text valid_until
  }
  trust_key_transitions {
    uuid transition_id PK
    text old_key_id FK
    text new_key_id FK
    blob statement
    blob signature
  }
  trust_verifier_state {
    text registry_id PK
    int trust_epoch PK
    int high_water_mark
    text accepted_document_hash
    text cache_valid_until
  }
  trust_active_incidents {
    uuid incident_id PK
    text severity
    text declared_at
    text closed_at
    text applied_at
    uuid last_event_id
    int last_aggregate_version
  }
  trust_verification_index {
    text channel_type PK
    text normalized_value PK
    uuid entry_id
    int sequence
  }
```

### Transaction Intelligence
```mermaid
erDiagram
  tx_rulesets ||--o{ tx_risk_rules : contem
  tx_abi_catalogs ||--o{ tx_supported_functions : contem
  tx_abi_catalogs ||--o{ tx_contract_profiles : contem
  tx_rulesets ||--o{ tx_analyses : "aplicado em"
  tx_abi_catalogs ||--o{ tx_analyses : "usado em"
  tx_analyses ||--o{ tx_findings : gera
  tx_analyses ||--o{ tx_state_deltas : mede

  tx_rulesets {
    text ruleset_version PK
    text content_hash
    text published_at
  }
  tx_risk_rules {
    text ruleset_version PK
    text rule_id PK
    text level
    text reason_code
  }
  tx_abi_catalogs {
    text catalog_version PK
    text content_hash
  }
  tx_supported_functions {
    text catalog_version PK
    text selector PK
    text function_name
    text abi_json
    text semantic_kind
    int exact_calldata_length
    bool requires_profile
  }
  tx_contract_profiles {
    text catalog_version PK
    int chain_id PK
    text address PK
    text standard
    int decimals
    text display_symbol
    text fixture_ref
  }
  tx_analyses {
    uuid analysis_id PK
    int chain_id
    text to_address
    text selector
    text mode
    text simulation_outcome
    text ruleset_version FK
    text catalog_version FK
    text highest_level
    bool undetermined
    int snapshot_block
    text created_at
  }
  tx_findings {
    uuid analysis_id PK
    text rule_id PK
    text rule_version
    text outcome
    text level
    text reason_code
    text evidence_json
  }
  tx_state_deltas {
    uuid analysis_id PK
    text account PK
    text asset PK
    text kind PK
    text before_value
    text after_value
  }
```

### Security Assurance
```mermaid
erDiagram
  sa_lab_engagements ||--o{ sa_findings : "origem LAB"
  sa_findings ||--o{ sa_regression_tests : verifica
  sa_findings }o--o{ sa_evidence : referencia
  sa_controls }o--o{ sa_evidence : comprova
  sa_controls ||--o{ sa_control_status_history : historico
  sa_evidence ||--o{ sa_public_evidence_view : "projeta (CQ-02)"

  sa_lab_engagements {
    uuid engagement_id PK
    text status
    text source_ref
    text target_commit
    text scope
  }
  sa_findings {
    uuid finding_id PK
    text origin
    text status
    text severity
    text root_cause
    text remediation_commit
  }
  sa_regression_tests {
    uuid test_id PK
    uuid finding_id FK
    text before_commit
    text before_result
    text after_commit
    text after_result
  }
  sa_evidence {
    uuid evidence_id PK
    text artifact_hash
    text kind
    text commit
    text environment
    text captured_at
    bool sanitized
  }
  sa_controls {
    text control_id PK
    text status
    text requirement_refs
  }
  sa_control_status_history {
    uuid change_id PK
    text control_id FK
    text old_status
    text new_status
  }
  sa_public_evidence_view {
    uuid evidence_id PK
    text summary
  }
```

### Incident Response
```mermaid
erDiagram
  ir_playbook_templates ||--o{ ir_incidents : "versão usada"
  ir_incidents ||--o{ ir_timeline_entries : registra
  ir_incidents ||--o{ ir_actions : contem
  ir_incidents ||--o{ ir_role_assignments : atribui
  ir_incidents ||--o{ ir_communications : registra
  ir_incidents ||--o{ ir_evidence_refs : preserva
  ir_evidence_refs ||--o{ ir_custody_entries : "custódia"
  ir_actions ||--o| ir_revocation_tracking : rastreia
  ir_signals }o--o| ir_incidents : "declara ou anexa"
  ir_revocation_tracking ||--o| ir_risk_acceptances : "exceção"

  ir_playbook_templates {
    text template_version PK
    text content_hash
  }
  ir_incidents {
    uuid incident_id PK
    text severity
    text source
    text status
    text template_version FK
    text declared_at
    text closure_outcome
    uuid false_alarm_confirmed_by
  }
  ir_timeline_entries {
    uuid incident_id PK
    int sequence PK
    text kind
    uuid actor_id
    uuid corrects_sequence
  }
  ir_actions {
    uuid action_id PK
    uuid incident_id FK
    text phase
    text status
    text external_ref
    text idempotency_key
  }
  ir_role_assignments {
    uuid assignment_id PK
    text role
    uuid person_id
    text started_at
    text ended_at
  }
  ir_communications {
    uuid communication_id PK
    text audience
    text channel
    text status
    uuid approver_id
  }
  ir_evidence_refs {
    uuid evidence_ref_id PK
    text artifact_hash
    text location
    text kind
    uuid collected_by
    text collected_at
    text classification
    bool sanitized
  }
  ir_custody_entries {
    uuid evidence_ref_id PK
    int sequence PK
    text entry_type
    uuid actor_id
    text occurred_at
    text purpose
    text hash_checked
  }
  ir_revocation_tracking {
    uuid action_id PK
    text state
    text trust_request_id
    uuid confirmation_event_id
    int previous_sequence
    int new_sequence
    text verification_result
    text verified_at
  }
  ir_risk_acceptances {
    uuid acceptance_id PK
    uuid action_id FK
    uuid proposed_by
    uuid approved_by
    text justification
    text evidence_refs_json
    uuid risk_owner_id
    text residual_risk
    text followup_plan
    text followup_due_at
    text approved_at
  }
  ir_signals {
    uuid signal_id PK
    text source
    uuid owner_id
    text state
    text decision
    text justification
    uuid incident_id
    text received_at
  }
```

### Shared
```mermaid
erDiagram
  shared_principals ||--o{ shared_role_grants : possui
  shared_principals ||--o{ shared_sessions : abre
  shared_audit_log ||--o{ shared_audit_checkpoints : "resumido por"
  shared_outbox ||--o{ shared_processed_events : "consumido em"
  shared_metric_counters {
    text metric PK
    text label_key PK
    text day PK
    int count
  }

  shared_principals {
    uuid principal_id PK
    text display_name
    text login
    text password_hash
    bool active
  }
  shared_role_grants {
    uuid principal_id PK
    text role PK
    uuid granted_by
  }
  shared_sessions {
    text token_hash PK
    uuid principal_id FK
    text created_at
    text idle_expires_at
    text absolute_expires_at
    text revoked_at
  }
  shared_audit_log {
    int sequence PK
    text prev_hash
    text entry_hash
    text actor
    text action
    text target
    text occurred_at
    text context
  }
  shared_audit_checkpoints {
    int sequence PK
    text entry_hash
    text audit_key_id
    blob signature
  }
  shared_outbox {
    uuid event_id PK
    text event_type
    int event_version
    text payload_json
    text occurred_at
    text dispatched_at
  }
  shared_processed_events {
    text consumer PK
    uuid event_id PK
    text processed_at
  }
```

### Base institucional regulatória (implementada, migration `0006_regulatory_registry`)
Pertence a Trust & Identity (ADR-0022). Fonte de dados: CVM e BCB (ODbL); sem dados pessoais.
```mermaid
erDiagram
  trust_reg_datasets ||--o{ trust_reg_runs : executa
  trust_reg_datasets ||--o{ trust_reg_entities : publica
  trust_reg_runs ||--o{ trust_reg_staging : carrega
  trust_reg_entities {
    text dataset PK
    text source_record_key PK
    text cnpj_root
    text cnpj_full "anulável (BCB só informa a raiz)"
    text legal_name
    text regulatory_status_raw
    text absent_since "registro que sumiu da fonte"
  }
```
- Identidade: `dataset` + `source_record_key`. O CNPJ é atributo; a raiz não identifica.
- Restrição: `cnpj_full` nulo ou com os 8 primeiros dígitos iguais a `cnpj_root`.
- Índices: `cnpj_full`, `cnpj_root` e (`source`, `regulatory_status_raw`).
- `trust_reg_datasets` guarda a versão publicada e o lease de concorrência; `trust_reg_runs` guarda o histórico (hash, contagens, código de erro); `trust_reg_staging` é esvaziada ao fim de cada execução.
## 4. Restrições (planned)
| ID | Tabela | Restrição | Origem |
|---|---|---|---|
| CN-01 | `trust_published_documents` | PK (`registry_id`, `sequence`); `sequence` > última publicada | I-TR-01 |
| CN-02 | `trust_registry_entries` | Único (`registry_id`, `channel_type`, `normalized_value`) quando `status = ACTIVE` (índice parcial) | I-TR-03 |
| CN-03 | `trust_registry_entries` | `status` não volta de `REVOKED` para `ACTIVE` (aplicação + trigger opcional) | I-TR-04 |
| CN-04 | Vigências | `not_before < expires_at` (CHECK) | I-TR-02 |
| CN-05 | `trust_verifier_state` | `high_water_mark` nunca diminui (aplicação + CHECK na atualização) | I-TR-09 |
| CN-06 | `trust_publication_requests` | `approver_id <> author_id` quando aprovado, exceto `is_emergency` com revisão em `trust_emergency_reviews` | ADR-0014 |
| CN-07 | `tx_analyses` | `chain_id = 31337` (CHECK) | I-TX-01 |
| CN-08 | Valores de token | Texto decimal de dígitos, sem sinal, até 78 dígitos | DM-04, I-TX-04 |
| CN-09 | `sa_findings` | `origin = 'LAB'` só com engajamento `CONFIRMED` (aplicação) | I-SA-01 |
| CN-10 | `sa_regression_tests` | `VERIFIED` exige `before_result = FAIL` e `after_result = PASS` | I-SA-05 |
| CN-11 | `ir_timeline_entries`, `shared_audit_log`, `trust_published_documents`, `sa_evidence` | Sem UPDATE ou DELETE pela aplicação | DM-03, ADR-0012 |
| CN-12 | `ir_actions` | `idempotency_key` único | Contrato `RevocationCommands` |
| CN-13 | `shared_sessions` | Somente hash do token; token bruto nunca gravado | ADR-0011 |
| CN-14 | `shared_audit_log` | `sequence` contínuo; `prev_hash` igual ao `entry_hash` anterior | ADR-0012 |
| CN-15 | `shared_outbox` | Inserção na mesma transação do agregado; `event_id` único | ADR-0015 |
| CN-16 | `shared_processed_events` | PK (`consumer`, `event_id`) para idempotência | ADR-0015 |
| CN-17 | `trust_publication_requests` | `approver_id <> author_id`; hash aprovado imutável após aprovação | ADR-0014, I-TR-13, I-TR-14 |
| CN-18 | `trust_verifier_state` | Chave (`registry_id`, `trust_epoch`) | I-TR-19 |
| CN-19 | `tx_findings` | `outcome` em (`TRIGGERED`, `NOT_TRIGGERED`, `NOT_EVALUATED`); `level` em (`INFO`, `CAUTION`, `HIGH`, `UNDETERMINED`); nenhum valor `SAFE` | I-TX-14 |
| CN-20 | `tx_state_deltas` | `before_value` e `after_value` como texto decimal de inteiro sem sinal até 78 dígitos; `kind` em (`NATIVE_BALANCE`, `TOKEN_BALANCE`, `ALLOWANCE`, `OPERATOR_APPROVAL`) | DM-04, I-TX-17 |
| CN-21 | `tx_contract_profiles` | `chain_id = 31337`; `decimals` entre 0 e 36 | ADR-0016 |
| CN-22 | `ir_custody_entries` | Somente inserção; `sequence` contínua por evidência | I-IR-15 |
| CN-23 | `ir_revocation_tracking` | `state` só avança na ordem do design §6; sem `CANCELLED` depois de `ACCEPTED_BY_TRUST` | I-IR-13, I-IR-14 |
| CN-24 | `ir_signals` | `decision = DISMISSED` exige `justification` não vazia | I-IR-12 |
| CN-25 | `ir_evidence_refs` | Sem exclusão pela aplicação, inclusive após o encerramento | I-IR-16 |
| CN-26 | `ir_risk_acceptances` | Todos os campos obrigatórios não vazios; `approved_by` diferente de `proposed_by` e do executor da revogação | I-IR-18 |
| CN-27 | `ir_incidents` | `closure_outcome` em (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`); `CLOSED_WITH_ACCEPTED_RISK` se e somente se houver aceitação de risco aprovada; `RESOLVED` proibido nesse caso | I-IR-17, I-IR-18 |
| CN-28 | `ir_incidents` | `FALSE_ALARM` exige `false_alarm_confirmed_by` diferente do comandante e de quem declarou | I-IR-19 |
| CN-29 | `ir_revocation_tracking` | `RISK_ACCEPTED` só a partir de `ACCEPTED_BY_TRUST`, `CONFIRMED` ou `FAILED` posterior ao aceite | I-IR-14, I-IR-18 |
| CN-30 | `trust_active_incidents` | Escrita só pelo consumidor de eventos de incidente (`trust.incident_projection`); aplicação idempotente por `shared_processed_events` e ordenada por `last_aggregate_version` (`last_event_id` rastreia e protege a escrita concorrente); `closed_at` preenchido é terminal; `declared_at` obrigatório e `severity` ausente só na lápide; nenhuma escrita por Incident Response | ADR-0017, ADR-0019 (proposto), I-TR-21 |
| CN-31 | `shared_metric_counters` | Só contagens agregadas por métrica, rótulo e dia; rótulos não contêm identificador consultado, texto, endereço nem IP | Q-INT-2, QA-SUS-02 |
| CN-32 | `shared_outbox` | `event_type` restrito aos eventos de integração do Context Map | ADR-0015 (nota do Lote 7) |
| CN-33 | `shared_role_grants` | `AUDIT_CUSTODIAN` não coexiste com `KEY_CUSTODIAN` nem `ADMIN` para o mesmo principal | SoD-07 |

## 5. Versionamento
| Item | Mecanismo |
|---|---|
| Registro | `sequence` por `registry_id`; documento publicado imutável; `schema_version` no payload (ADR-0010) |
| Chaves | `key_id`; status e vigência; `trust_key_transitions` |
| Regras de risco e ABIs | `ruleset_version` e `catalog_version` imutáveis; cada análise grava as versões usadas |
| Playbook | `template_version` imutável; incidente guarda a versão usada |
| Eventos | Campo `version` por tipo no envelope do Shared Kernel |
| Schema do banco | Migrations Alembic, uma por mudança, com plano de reversão (ADR-0004) |
| API | Prefixo `/api/v1`; detalhes no Lote 8 |

## 6. Classificação e retenção
Classificação:
- **Público:** pode ser publicado (registro assinado, âncoras, catálogo de funções, evidências sanitizadas).
- **Interno:** uso da equipe (análises sintéticas, regras, playbook, incidentes simulados).
- **Confidencial:** dados de pessoas e controle de acesso (principais, papéis, auditoria completa).
- **Secreto:** nunca no banco nem no Git (chaves privadas, `APP_SECRET_KEY`, token bruto de sessão).

| Dado | Classe | Retenção proposta | Observação |
|---|---|---|---|
| Documentos publicados e chaves públicas | Público | Permanente durante o projeto | Necessário para auditoria de versões |
| Entradas e rascunhos do registro | Interno | Permanente durante o projeto | Dados sintéticos |
| Índice de verificação (CQ-01) | Público | Reconstruído a cada documento aceito | Derivado |
| Identificador consultado e texto de mensagem | — | **Não armazenado** | Só contadores agregados por estado e motivo |
| IP do cliente | Confidencial | Somente em memória, para rate limit | Não persistido |
| Análises de transação | Interno | Até o fim do evento ou limpeza manual | Somente dados sintéticos |
| Achados e evidências | Interno; público quando sanitizado | Durante o projeto | Sem segredos (I-SA-06) |
| Incidentes e timeline | Interno | Durante o projeto | Exercício simulado |
| Principais e papéis | Confidencial | Enquanto a conta existir | Nome, login e hash de senha (Argon2id) |
| Sessões | Confidencial | Removidas após expiração absoluta mais margem curta | Somente hash |
| Auditoria e checkpoints | Confidencial | Durante o projeto, sem exclusão | Exportação de checkpoints fora do banco |
| Logs de aplicação | Interno | Proposta P-SEC-12 (30 dias), pendente de aprovação (Q-DM-1) | Sanitizados, sem PII |

## Questões abertas
- **Q-ARCH-5 (decidida):** um único banco SQLite, com separação lógica por contexto e transações atômicas.
- **Atualização de 2026-12 (Incident Response e projeção em Trust, não aplicada em banco):** migrations `0003_incident_response` (`ir_incidents` e `ir_incident_events`, que implementam de forma reduzida `ir_incidents` e `ir_timeline_entries` deste documento: sem `actor`, com `position`), `0004_incident_closed_terminal` e `0005_trust_active_incidents` (`last_aggregate_version`, `declared_at` obrigatório). Divergências entre este modelo e o código estão em `specs/incident-response/implementation-status.md`.
- **Atualização de 2026-11-28 (Lote 7):** `trust_active_incidents` (ADR-0017), `shared_metric_counters` (Q-INT-2) e restrições CN-30 a CN-33.
- **Atualização de 2026-11-28 (fechamento do Lote 6):** `ir_risk_acceptances`, `closure_outcome` e `false_alarm_confirmed_by` em `ir_incidents`, restrições CN-26 a CN-29.
- **Atualização de 2026-11-28 (Lote 6):** Incident Response ganhou `ir_signals`, `ir_custody_entries` e `ir_revocation_tracking`, campos de coleta em `ir_evidence_refs` e as restrições CN-22 a CN-25.
- **Atualização de 2026-11-28 (Lote 4):** Transaction Intelligence ganhou `tx_contract_profiles` (ADR-0016) e `tx_state_deltas`; `tx_findings` passa a guardar todas as regras avaliadas, inclusive `NOT_TRIGGERED` e `NOT_EVALUATED`; restrições CN-19 a CN-21.
- **Atualização de 2026-11-28 (Lote 3):** acrescentadas as tabelas `shared_outbox` e `shared_processed_events` (ADR-0015) e as restrições CN-15 a CN-18. Nos diagramas, `trust_registry_drafts` foi substituída por `trust_publication_requests` e `trust_emergency_reviews` (ADR-0014), e `trust_verifier_state` ganhou `trust_epoch` na chave (I-TR-19).
- **Q-DM-1:** retenção exata de logs e sessões; proposta em `specs/security-lab/design.md` §F.4 (P-SEC-12, P-SEC-13), ainda aberta.
- **Q-DM-2:** se o login do operador for e-mail, ele é PII; avaliar identificador sem PII para a demo.
