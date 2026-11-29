# Sequências — VERITY

- Status: **planned**. As sequências descrevem o comportamento alvo; nada está implementado.
- Referências: `docs/domain/*.md` (casos de uso UC-*, invariantes I-*), `docs/architecture/c4.md`, ADR-0003, ADR-0005, ADR-0009, ADR-0010, ADR-0011, ADR-0012.
- Convenção: `FE` = Web App, `API` = routers e middlewares, `UC` = caso de uso na camada `application`.
- Atualização de 2026-11-28 (Lote 3): onde aparece `Event bus`, eventos críticos são gravados na outbox na mesma transação e despachados depois (ADR-0015). A ordem normativa das checagens do documento está em `specs/trust-verification/design.md` §6.

## SQ-01 — Verificação de URL (UC-TR-01)

```mermaid
sequenceDiagram
  autonumber
  actor U as Investidor
  participant FE as Web App
  participant API as API (rate limit, validação)
  participant UC as VerifyIdentifier
  participant N as IdentifierNormalizer
  participant TS as TrustState
  participant IDX as Índice de verificação (CQ-01)
  participant P as VerificationPolicy
  participant BUS as Event bus

  U->>FE: cola URL
  FE->>API: POST /api/v1/verifications {input_type: URL_ORIGIN, value}
  API->>API: rate limit, tamanho ≤ 2048, schema
  alt limite excedido ou entrada inválida
    API-->>FE: 429 ou 422
    FE-->>U: UNABLE_TO_CONFIRM com orientação
  else entrada aceita
    API->>UC: executar
    UC->>N: normalizar (WHATWG + UTS #46, ADR-0010)
    alt falha, esquema não https ou userinfo
      N-->>UC: NORMALIZATION_FAILED / UNSUPPORTED_SCHEME / USERINFO_PRESENT
    else normalizado
      UC->>TS: documento vigente e cache válido?
      alt cache expirado
        UC->>UC: atualizar registro (SQ-03)
      end
      UC->>IDX: buscar correspondência exata por origem
    end
    UC->>P: resultados das checagens
    P-->>UC: state + reason_codes + registry_version + checked_at
    UC->>BUS: VerificationCompleted (sem o identificador bruto)
    UC-->>API: VerificationResult
    API-->>FE: 200 resultado
    FE-->>U: estado, motivo, versão, horário, próxima ação e explicação da Lina
  end
```

Regras: qualquer exceção, timeout ou dado inconsistente no caminho resulta em `UNABLE_TO_CONFIRM` (I-TR-07). O índice CQ-01 só contém entradas do documento assinado aceito.

## SQ-02 — Verificação de texto de mensagem `MESSAGE_TEXT` (UC-TR-10)
O usuário cola o texto integral ou parcial de uma mensagem recebida (e-mail, SMS, chat). O sistema extrai identificadores de forma determinística e verifica cada um. O código de referência institucional é uma modalidade distinta, descrita em SQ-09 (decisão Q-ARCH-2). Regras do extrator: `specs/trust-verification/design.md` §3.1.

```mermaid
sequenceDiagram
  autonumber
  actor U as Investidor
  participant FE as Web App
  participant API as API
  participant EX as IdentifierExtractor (Trust, application)
  participant UC as VerifyIdentifier

  U->>FE: cola texto da mensagem
  FE->>API: POST /api/v1/verifications/message {text}
  API->>API: rate limit, tamanho máximo, schema
  API->>EX: extrair URLs, e-mails, telefones, carteiras
  Note over EX: sem abrir links, sem consultar rede, sem LLM
  alt nenhum identificador encontrado
    EX-->>API: lista vazia
    API-->>FE: UNABLE_TO_CONFIRM (NO_IDENTIFIER_FOUND)
  else identificadores encontrados (limite por mensagem)
    loop cada identificador
      API->>UC: verificar (SQ-01 a partir da normalização)
      UC-->>API: resultado individual
    end
    API-->>FE: lista de resultados individuais
  end
  FE-->>U: um resultado por identificador e orientação de canal independente
```

Regras:
- A mensagem inteira nunca recebe `RECOGNIZED`. Só identificadores recebem estado; um link reconhecido não torna a mensagem confiável.
- O texto não é persistido, registrado em log nem incluído em eventos (`context-map.md`).
- Texto exibido de volta é tratado como dado não confiável na interface (sem renderizar HTML).

## SQ-03 — Validação de assinatura, vigência e sequência do registro (UC-TR-07)

```mermaid
sequenceDiagram
  autonumber
  participant UC as RefreshTrustedRegistry
  participant SRC as Fonte do documento publicado
  participant TS as TrustState
  participant CAN as Canonicalizer (JCS)
  participant V as Ed25519 verifier
  participant CLK as Clock
  participant BUS as Event bus

  UC->>SRC: obter documento (timeout)
  alt indisponível ou timeout
    SRC-->>UC: erro
    UC->>TS: manter documento anterior se ainda válido e dentro do TTL
    Note over UC,TS: senão, verificações retornam UNABLE_TO_CONFIRM (REGISTRY_UNAVAILABLE ou CACHE_EXPIRED)
  else documento recebido
    UC->>UC: validar schema e schema_version
    UC->>TS: key_id está na âncora e não revogado?
    UC->>CAN: prefixo VERITY-REGISTRY-v1 + JCS(payload)
    UC->>V: verificar(assinatura, bytes, chave pública)
    UC->>CLK: agora
    UC->>UC: not_before ≤ agora < expires_at
    UC->>TS: sequence vs marca d'água
    alt sequence < marca d'água
      UC->>BUS: RollbackDetected
      Note over UC: rejeitar (ROLLBACK_DETECTED)
    else sequence = marca d'água e hash diferente
      Note over UC: rejeitar (SEQUENCE_CONFLICT)
    else todas as checagens passam
      UC->>TS: aceitar documento, avançar marca d'água, cache até min(TTL, expires_at)
      UC->>UC: reconstruir índice CQ-01
    end
  end
```

Regras: a ordem garante que nenhum dado do payload é usado antes da verificação da assinatura (FR-TR-01). A rejeição nunca diminui a marca d'água (I-TR-09).

## SQ-04 — Revogação de entrada (UC-TR-04)

```mermaid
sequenceDiagram
  autonumber
  actor P as PUBLISHER
  participant API as API (sessão, CSRF, RBAC)
  participant UC as RevokeChannel
  participant R as Registry
  participant PUB as PublishRegistry (SQ-05)
  participant AUD as Audit chain
  participant BUS as Event bus

  P->>API: POST /api/v1/admin/registry/entries/{id}/revoke {reason}
  API->>API: validar sessão, CSRF, papel PUBLISHER
  API->>UC: executar
  UC->>R: marcar entrada REVOKED no rascunho (I-TR-04)
  UC->>AUD: registrar pedido (ator, motivo)
  UC->>PUB: publicar nova sequência
  PUB-->>UC: sequence anterior e nova
  UC->>AUD: registrar efetivação
  UC->>BUS: ChannelRevoked {entry_id, previous_sequence, new_sequence}
  UC-->>API: 200
```

A revogação só vale para verificadores depois que a nova sequência é aceita (SQ-03). Até lá o documento anterior continua vigente; por isso a vigência do registro e o TTL do cache precisam ser curtos (Q-TR-2).

## SQ-05 — Publicação com dupla aprovação (UC-TR-02, UC-TR-11, UC-TR-12, UC-TR-03)
Aprovação dupla obrigatória (ADR-0014) e assinatura no Offline Signer (ADR-0013), decisões Q-TR-3 e Q-ARCH-1.

```mermaid
sequenceDiagram
  autonumber
  actor O as OPERATOR
  actor P as PUBLISHER (outra pessoa)
  actor K as KEY_CUSTODIAN
  participant API as API
  participant UC as PublishRegistry
  participant CAN as Canonicalizer
  participant S as Offline Signer CLI
  participant V as Ed25519 verifier
  participant AUD as Audit chain
  participant BUS as Event bus

  O->>API: submeter rascunho para aprovação
  API->>AUD: registrar submissão
  P->>API: aprovar rascunho
  API->>API: aprovador ≠ autor (separação de funções)
  API->>UC: preparar publicação
  UC->>UC: PublicationPolicy (I-TR-01 a I-TR-05)
  UC->>CAN: bytes canônicos com sequence+1, issued_at, not_before, expires_at, key_id
  UC-->>K: bytes canônicos (hex) e hash para assinatura
  K->>S: assinar com chave privada local
  S-->>K: assinatura
  K->>API: enviar assinatura
  API->>UC: concluir publicação
  UC->>V: verificar assinatura com a chave pública de key_id
  alt assinatura inválida ou payload diferente do aprovado
    UC->>AUD: registrar rejeição
    UC-->>API: erro, nenhuma sequência consumida
  else válida
    UC->>UC: gravar SignedRegistryDocument imutável e gerar artefato público
    UC->>AUD: registrar publicação + checkpoint (ADR-0012)
    UC->>BUS: RegistryPublished
  end
```

## SQ-06 — Rotação de chave (UC-TR-05)

```mermaid
sequenceDiagram
  autonumber
  actor K1 as KEY_CUSTODIAN
  actor K2 as Segundo aprovador
  participant S as Offline Signer CLI
  participant API as API
  participant UC as RotateSigningKey
  participant KR as SigningKeyRepository
  participant AUD as Audit chain
  participant BUS as Event bus

  K1->>S: gerar nova chave (script explícito)
  K1->>S: assinar KeyTransitionStatement com a chave atual
  K1->>API: registrar nova chave pública + declaração
  API->>UC: executar
  UC->>UC: KeyRotationPolicy: declaração assinada pela chave ACTIVE, vigências sobrepostas
  K2->>API: aprovar rotação (obrigatório, pessoa diferente de K1, ADR-0014)
  UC->>KR: nova chave ACTIVE; anterior RETIRED após sobreposição
  UC->>AUD: registrar rotação
  UC->>BUS: SigningKeyRotated
  Note over API: próxima publicação (SQ-05) usa a nova chave; âncoras públicas incluem a declaração
```

Regra de emergência: se a chave atual estiver comprometida, uma declaração assinada por ela não é confiável. A nova âncora precisa chegar aos verificadores por canal independente (novo build do frontend com a chave fixada e publicação em canal oficial). O procedimento detalhado está em `docs/security/key-management.md` §10 (recuperação por nova época).

## SQ-07 — Análise e simulação de transação (UC-TX-01, UC-TX-02)

```mermaid
sequenceDiagram
  autonumber
  actor U as Usuário
  participant API as API
  participant UC as AnalyzeTransaction
  participant D as CallDecoder
  participant PA as PermissionAnalyzer
  participant RA as RecognitionAdapter (ACL)
  participant TR as RecognitionQuery (Trust)
  participant RE as RiskEvaluator
  participant EVM as AnvilAdapter (ACL)
  participant AN as Anvil 31337

  U->>API: POST /api/v1/transactions/analyses {chain_id, from, to, value, data, simulate}
  API->>UC: executar
  UC->>UC: chain_id = 31337? checksum? tamanho da calldata?
  alt inválido
    UC-->>API: CHAIN_NOT_ALLOWED ou INPUT_INVALID
  else válido
    UC->>D: decodificar pelo AbiCatalog
    D-->>UC: DecodedCall ou UNKNOWN_FUNCTION
    UC->>PA: derivar permissões
    UC->>RA: reconhecer to, spender, operador
    RA->>TR: lookup
    TR-->>RA: resultado ou erro
    RA-->>UC: KNOWN / UNKNOWN / UNAVAILABLE
    UC->>RE: aplicar RuleSet versionado
    opt simulate = true
      UC->>EVM: simular
      EVM->>EVM: endpoint e chain ID na allowlist?
      EVM->>AN: evm_snapshot
      EVM->>AN: ler saldo e allowance (antes)
      EVM->>AN: executar como from (conta sintética)
      EVM->>AN: ler saldo e allowance (depois)
      EVM->>AN: evm_revert(snapshot)
      alt nó indisponível, timeout ou revert falhou
        EVM-->>UC: SIMULATION_UNAVAILABLE
      else concluída
        EVM-->>UC: StateDelta em unidades mínimas
      end
    end
    UC-->>API: análise com modo STATIC ou SIMULATED, achados e justificativas
  end
```

Regras: I-TX-01 a I-TX-13. A transação nunca é enviada a outra rede; nenhuma assinatura do usuário é solicitada.

Atualização de 2026-11-28 (Lote 4): a ordem normativa de validação está em `specs/transaction-intelligence/design.md` §4 e inclui perfil de contrato (ADR-0016); o bloco `opt simulate` é detalhado em SQ-10, com fila serializada, conferência de chain ID, limite de gás, timeouts e conferência do revert (I-TX-14 a I-TX-18). Em `demo-public`, o bloco de simulação não é executado e o resultado é `SIMULATION_UNAVAILABLE`.

## SQ-10 — Simulação serializada no Anvil local (UC-TX-02, detalhe de SQ-07)

```mermaid
sequenceDiagram
  autonumber
  participant UC as SimulateTransaction
  participant Q as Fila de simulação (P-TX-08)
  participant EVM as AnvilAdapter (ACL)
  participant AN as Anvil 31337
  participant DC as StateDeltaCalculator
  participant RE as RiskEvaluator

  alt ambiente demo-public
    UC-->>UC: SIMULATION_UNAVAILABLE (sem conexão)
  else local-dev ou test
    UC->>Q: pedir vez
    alt fila cheia
      Q-->>UC: SIMULATOR_BUSY
    else vez concedida
      UC->>EVM: simular(request, profile) com timeout total P-TX-06
      EVM->>EVM: endpoint na allowlist (P-TX-13)
      EVM->>AN: eth_chainId (timeout P-TX-07)
      alt chain ID diferente de 31337
        EVM-->>UC: CHAIN_NOT_ALLOWED
      else 31337
        EVM->>AN: evm_snapshot + número do bloco
        EVM->>AN: leituras antes (eth_getBalance, balanceOf, allowance, isApprovedForAll)
        EVM->>AN: executar como from sintético, gás ≤ P-TX-05
        EVM->>AN: recibo (status, gás, logs)
        EVM->>AN: leituras depois (mesmas chamadas)
        EVM->>AN: evm_revert(snapshot)
        EVM->>AN: conferir bloco e leitura de controle
        alt revert não confirmado
          EVM-->>UC: SIMULATION_UNAVAILABLE (SNAPSHOT_REVERT_FAILED) + alerta, simulador bloqueado
        else timeout em qualquer passo
          EVM->>AN: tentar evm_revert
          EVM-->>UC: SIMULATION_UNAVAILABLE (SIMULATION_TIMEOUT)
        else concluída
          EVM-->>UC: leituras, recibo, bloco do snapshot
          UC->>DC: delta = depois − antes (inteiros em unidade-base)
          UC->>RE: avaliar R-TX-002, 017, 018, 019 com evidência
        end
      end
      UC->>Q: liberar vez
    end
  end
```

Regras: simulação vale só para o estado da fixture local e não garante o resultado real (design §10).

## SQ-11 — Revogação verificável e encerramento com critérios (UC-IR-05, UC-IR-14, UC-IR-15, UC-IR-09)
Detalha a parte final de SQ-08 (Lote 6). Regras em `specs/incident-response/design.md` §6, §7 e §10.

```mermaid
sequenceDiagram
  autonumber
  actor C as INCIDENT_COMMANDER
  participant IR as Incident Response
  participant TR as Trust (RevocationCommands, VerifyIdentifier)
  participant OB as Outbox (ADR-0015)
  participant EVS as Evidence store
  participant AUD as Audit chain
  actor AC as Custodiante de auditoria

  C->>IR: pedir revogação (REQUESTED)
  IR->>TR: revoke(idempotency_key)
  TR-->>IR: aceito (ACCEPTED_BY_TRUST)
  Note over TR: publicação emergencial assinada no Offline Signer
  OB-->>IR: ChannelRevoked ou SigningKeyRevoked (CONFIRMED)
  loop a cada 30 s, até 10 min (P-IR-03)
    IR->>TR: verificar identificador revogado ou âncoras da chave
    TR-->>IR: NOT_RECOGNIZED + CHANNEL_REVOKED, sequence ≥ new_sequence / KEY_REVOKED
  end
  alt verificação aprovada
    IR->>IR: rastreamento VERIFIED, ação DONE
  else prazo esgotado
    IR->>IR: FAILED (REVOCATION_NOT_VERIFIED), sugestão de escalonamento
  end
  C->>IR: encerrar
  IR->>EVS: reconferir hashes de todas as evidências
  EVS-->>IR: iguais ou INTEGRITY_MISMATCH
  IR->>IR: ClosurePolicy CL-01 a CL-07
  alt algum critério falha
    IR-->>C: CLOSURE_BLOCKED com motivos
  else critérios atendidos
    IR->>AUD: resumo de encerramento com manifesto de evidências
    IR-->>AC: pedido de checkpoint
    AC->>AUD: assinatura do checkpoint (Offline Signer)
    IR->>IR: CL-08 atendido, incidente CLOSED (RESOLVED)
    IR->>OB: IncidentClosed
  end
```

Atualização do fechamento do Lote 6: a ClosurePolicy também avalia CL-09 (equipe mínima e segregação). Se alguma revogação estiver em `RISK_ACCEPTED` (SQ-12), o resultado é `CLOSED_WITH_ACCEPTED_RISK`, nunca `RESOLVED`.

## SQ-12 — Aceitação excepcional de risco de revogação não verificada (UC-IR-17)
Regras em `specs/incident-response/design.md` §6.1 e §10.1 (decisão Q-IR-2).

```mermaid
sequenceDiagram
  autonumber
  actor C as INCIDENT_COMMANDER
  actor A as Aprovador independente (PUBLISHER ou KEY_CUSTODIAN)
  participant IR as Incident Response
  participant AUD as Audit chain

  Note over IR: revogação em ACCEPTED_BY_TRUST, CONFIRMED ou FAILED, verificação esgotada (P-IR-03)
  C->>IR: propor aceitação de risco (step-up)
  IR->>IR: exigir justificativa, evidências, responsável, risco residual, plano
  alt item ausente
    IR-->>C: RISK_ACCEPTANCE_INCOMPLETE
  else completa
    IR->>AUD: proposta registrada
    A->>IR: aprovar (step-up)
    IR->>IR: aprovador ≠ comandante e ≠ executor da revogação?
    alt pessoa impedida
      IR-->>A: SOD_CONFLICT
    else independente
      IR->>IR: rastreamento RISK_ACCEPTED (não VERIFIED)
      IR->>AUD: aprovação e conteúdo registrados
      Note over IR: encerramento possível só como CLOSED_WITH_ACCEPTED_RISK
    end
  end
```

## SQ-13 — Projeção de incidentes ativos e revogação emergencial sem ciclo (ADR-0017, Lote 7)

```mermaid
sequenceDiagram
  autonumber
  participant IR as Incident Response
  participant OB as Outbox (ADR-0015)
  participant CON as IncidentLifecycleConsumer (Trust)
  participant PRJ as trust_active_incidents
  participant TR as RevocationCommands (Trust)

  IR->>OB: IncidentDeclared (mesma transação da declaração)
  OB-->>CON: entrega (pelo menos uma vez)
  CON->>CON: event_id já processado?
  alt duplicado
    CON-->>OB: ignorar (idempotente)
  else novo
    CON->>PRJ: incidente ativo + horário de aplicação
    CON->>CON: registrar atraso (aplicação − occurred_at)
  end
  IR->>TR: revogação emergencial {incident_id, idempotency_key}
  TR->>PRJ: incident_id ativo?
  alt ausente ou encerrado
    TR-->>IR: INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED (retentável, sem efeito)
    IR->>IR: manter REQUESTED; nova tentativa com a mesma idempotency_key
  else ativo
    TR->>TR: seguir via emergencial (ADR-0014)
  end
  IR->>OB: IncidentClosed (no encerramento)
  OB-->>CON: entrega
  CON->>PRJ: marcar encerrado
```

Falha persistente do consumidor gera alerta e sinal para Incident Response; a projeção pode ser reconstruída de forma idempotente a partir dos eventos de incidentes.

## SQ-08 — Incidente com revogação emergencial (UC-IR-01 a UC-IR-09)

```mermaid
sequenceDiagram
  autonumber
  actor R as INCIDENT_RESPONDER
  actor C as INCIDENT_COMMANDER
  participant IR as Incident Response
  participant TRA as TrustRevocationAdapter
  participant TR as RevocationCommands (Trust)
  participant AUD as Audit chain
  participant BUS as Event bus

  R->>IR: declarar incidente (P0, 0–2 min)
  IR->>AUD: IncidentDeclared
  R->>IR: designar comandante e escriba
  R->>IR: preservar evidências iniciais (hash)
  C->>IR: triar e definir SEV1 (P1)
  C->>IR: pedir revogação de entrada ou chave (P2)
  IR->>IR: ação IN_PROGRESS
  IR->>TRA: revogar {incident_id, action_id, alvo, motivo}
  TRA->>TR: chamada com chave de idempotência
  TR->>TR: checar papel do mesmo ator (PUBLISHER ou KEY_CUSTODIAN)
  alt sem papel ou Trust indisponível
    TR-->>TRA: FORBIDDEN ou erro
    TRA-->>IR: falha
    IR->>IR: ação FAILED, atraso registrado, nova tentativa idempotente
  else aceito
    TR->>TR: revogar e publicar (SQ-04 e SQ-05, via de emergência)
    TR->>BUS: ChannelRevoked ou SigningKeyRevoked
    BUS->>IR: evento de confirmação
    IR->>IR: ação DONE com sequência anterior e nova (I-IR-04)
  end
  opt evento não chegou no tempo-alvo
    IR->>TR: RevocationCommands.status (reconciliação)
  end
  C->>IR: aprovar comunicação por canal independente (P3)
  C->>IR: encerrar (ClosurePolicy, I-IR-07)
  IR->>BUS: IncidentClosed
```

Via de emergência (decisão Q-IR-1, ADR-0014): a revogação durante incidente tem aprovação única, só revoga, exige `incident_id` ativo e cria revisão posterior obrigatória por outra pessoa (UC-TR-13). A nova versão do registro ainda precisa ser assinada no Offline Signer. O incidente não encerra com revisão pendente.

## SQ-09 — Verificação de código de referência institucional (UC-TR-01, `INSTITUTION_REFERENCE_CODE`)

```mermaid
sequenceDiagram
  autonumber
  actor U as Investidor
  participant FE as Web App
  participant API as API
  participant UC as VerifyIdentifier
  participant N as IdentifierNormalizer
  participant TS as TrustState
  participant IDX as Índice de verificação (CQ-01)

  U->>FE: digita o código citado na comunicação
  FE->>API: POST /api/v1/verifications {input_type: INSTITUTION_REFERENCE_CODE, value}
  API->>API: rate limit, tamanho, schema
  API->>UC: executar
  UC->>N: NFKC, remover espaços e hífens, maiúsculas, [A-Z0-9], comprimento P-TR-07
  alt formato inválido
    N-->>UC: INPUT_INVALID
    UC-->>API: UNABLE_TO_CONFIRM
  else normalizado
    UC->>TS: documento vigente e cache válido? (SQ-03 se expirado)
    UC->>IDX: buscar código exato
    alt entrada ACTIVE e vigente
      UC-->>API: RECOGNIZED + display_label + canais vinculados
    else revogada ou fora da vigência
      UC-->>API: NOT_RECOGNIZED (CHANNEL_REVOKED, ENTRY_EXPIRED)
    else ausente
      UC-->>API: NOT_RECOGNIZED (NO_MATCH)
    end
  end
  API-->>FE: resultado
  FE-->>U: estado, rótulo da comunicação, canais vinculados e aviso de que o código não autentica a mensagem
```

Regra (I-TR-18): os códigos fazem parte do registro público e podem ser copiados para mensagens falsas. O usuário deve conferir se a mensagem veio de um dos canais vinculados.

Atualização do Lote 7 (ADR-0017): em SQ-08 e SQ-11, a checagem de incidente ativo feita por Trust na via emergencial usa apenas a projeção local descrita em SQ-13; Trust nunca chama Incident Response.
