# Domínio — Trust & Identity

- Status: **planned**. Nenhum elemento deste documento está implementado.
- Referências: `docs/architecture/blueprint.md` §5, ADR-0003, ADR-0009, ADR-0010, ADR-0011, ADR-0012, ADR-0013, ADR-0014, ADR-0015, `docs/security/key-management.md`, `specs/trust-verification/requirements.md` (FR-TR-01 a FR-TR-14), `docs/architecture/context-map.md`, `docs/architecture/decision-register.md`.
- Este documento modela o domínio. Algoritmos de canonicalização estão no ADR-0010; parâmetros, validação do documento, API e cache estão em `specs/trust-verification/design.md`.
- Atualizado em 2026-11-28 (Lote 3) com as decisões Q-TR-1, Q-TR-2, Q-TR-3, Q-ARCH-1, Q-ARCH-2 e Q-TM-2.
- Atualizado em 2026-11-28 (Lote 7): projeção de incidentes ativos (ADR-0017, I-TR-21, AC-TR-19) e classificação de eventos (Q-INT-2): `VerificationCompleted` passa a ser contador agregado, não evento publicado.

## 1. Objetivo e limites
**Objetivo:** manter um registro institucional sintético, versionado e assinado com Ed25519, e responder se um identificador corresponde a esse registro.

**Dentro do contexto:** entradas de canais e identidades, publicação e assinatura, vigência, sequência anti-rollback, revogação de entradas e chaves, rotação de chaves, verificação e estado de confiança do verificador.

**Também dentro do contexto:** extrair identificadores de texto de mensagem colado (`MESSAGE_TEXT`) e verificar códigos de referência institucional (`INSTITUTION_REFERENCE_CODE`), aprovação dupla de publicações e integração com o Offline Signer.

**Fora do contexto:** julgar o conteúdo ou a intenção de mensagens (a extração só localiza identificadores), fazer scraping de URLs, afirmar fraude, analisar transações (Transaction Intelligence), conduzir incidentes (Incident Response) e decidir sobre investimentos.

## 2. Linguagem ubíqua
| Termo | Significado |
|---|---|
| Registro (Registry) | Documento canônico e assinado com as entradas reconhecidas de um `registry_id`. |
| Entrada (Registry Entry) | Um canal ou identidade sintética com tipo, valor normalizado, status e vigência individual. |
| Identificador bruto | Texto recebido do usuário, ainda não confiável. |
| Identificador normalizado | Resultado da normalização do ADR-0010 para um tipo de canal. Único objeto comparável. |
| Tipo de canal | `DOMAIN`, `URL_ORIGIN`, `EMAIL`, `PHONE_TEST`, `WALLET`, `INSTITUTION_REFERENCE_CODE`. |
| Modalidade de entrada (`input_type`) | Um tipo de canal, ou `MESSAGE_TEXT` para texto de mensagem colado. |
| Texto de mensagem (`MESSAGE_TEXT`) | Texto integral ou parcial colado pelo usuário; não persistido; fonte de identificadores extraídos. |
| Código de referência institucional | Código emitido pela instituição para uma comunicação, publicado no registro com rótulo e canais vinculados. Prova apenas que o código existe. |
| Canais vinculados | Entradas autorizadas a citar um código de referência. |
| Época de confiança (`trust_epoch`) | Geração da âncora de confiança; muda na recuperação de chave comprometida. |
| Pedido de publicação | Alteração preparada por uma pessoa, aprovada por outra e assinada no Offline Signer. |
| Aprovação dupla | Duas pessoas distintas: quem prepara e quem aprova (ADR-0014). |
| Revogação emergencial | Revogação com aprovação única durante incidente, seguida de revisão posterior obrigatória. |
| Offline Signer | Componente fora do processo web que detém a chave privada e assina (ADR-0013). |
| Publicação | Ato de assinar e disponibilizar uma nova versão do registro. |
| Sequência | Inteiro estritamente crescente por `registry_id`; identifica a versão. |
| Vigência | Intervalo `[not_before, expires_at)` em que um registro ou entrada vale. |
| Revogação de entrada | Retirada de uma entrada, efetiva a partir da próxima publicação. |
| Revogação de chave | Retirada de confiança de uma chave de assinatura. |
| Âncora de confiança | Conjunto de chaves públicas (`key_id`) que o verificador aceita, obtido por bootstrap documentado. |
| Marca d'água de sequência | Maior sequência confiável já aceita pelo verificador; nunca diminui. |
| Rollback | Apresentação de registro com sequência menor que a marca d'água. |
| Equivocação | Dois documentos diferentes com a mesma sequência e chave. |
| Frescor | Garantia de que o registro usado está vigente e o cache não expirou. |
| Resultado de verificação | `RECOGNIZED`, `NOT_RECOGNIZED` ou `UNABLE_TO_CONFIRM` (ADR-0009) com `reason_codes`. |

## 3. Entidades e Value Objects
**Entidades**
- `RegistryEntry`: `entry_id`, `channel_type`, `normalized_value`, `status` (`ACTIVE`, `REVOKED`), `validity`, `display_label`, metadados mínimos; `bound_channels` quando o tipo é `INSTITUTION_REFERENCE_CODE`.
- `PublicationRequest`: `request_id`, autor, aprovador, estado (`DRAFT`, `SUBMITTED`, `APPROVED`, `SIGNING_REQUESTED`, `PUBLISHED`, `REJECTED`, `APPROVAL_EXPIRED`, `SIGNATURE_REJECTED`), hash do conteúdo aprovado, marca de emergência e `incident_id` opcional.
- `EmergencyReview`: revisão posterior obrigatória de uma revogação emergencial, com revisor, prazo e resultado.
- `SigningKey`: `key_id`, chave pública, `status` (`PENDING`, `ACTIVE`, `RETIRED`, `REVOKED`), `valid_from`, `valid_until`. A chave privada não é parte do modelo.

**Value Objects**
- `RegistryId`, `Sequence` (inteiro ≥ 1), `KeyId`, `EntryId`.
- `ValidityWindow` (`not_before`, `expires_at`, com `not_before < expires_at`).
- `PublicKey` (32 bytes), `Signature` (64 bytes), `CanonicalBytes`, `DocumentHash` (SHA-256).
- `ChannelType`, `RawIdentifier`, `NormalizedIdentifier` (só construído pelo `IdentifierNormalizer`), `ChainId` (para `WALLET`).
- `VerificationState`, `ReasonCode`, `VerificationResult` (`state`, `reason_codes`, `registry_version`, `checked_at`, `next_safe_action`).
- `SignedRegistryDocument` (payload canônico, assinatura, `key_id`, hash). Imutável.
- `KeyTransitionStatement`: declaração de nova chave assinada pela chave confiável anterior.
- `RevocationReason` (código e texto curto; pode citar `incident_id`).
- `InputType`, `MessageText` (limitado em tamanho, nunca persistido), `ExtractedIdentifier` (tipo, valor bruto, posição), `ReferenceCode`.
- `TrustEpoch` (inteiro), `ApprovalRecord` (pessoa, papel, horário, hash aprovado), `SigningRequest` (bytes canônicos, hash, `sequence`, validade, aprovações).
- `KeyRevocationStatement`: declaração de revogação de chave assinada no Offline Signer.

## 4. Agregados e Aggregate Roots
| Agregado | Root | Conteúdo | Fronteira de consistência |
|---|---|---|---|
| Registro | `Registry` | Entradas de trabalho, `PublicationRequest`, `EmergencyReview`, última sequência publicada, histórico de `SignedRegistryDocument` | Publicação, aprovação dupla, unicidade de entrada ativa, sequência crescente |
| Chave de assinatura | `SigningKey` | Status, vigência, declarações de transição | Ciclo de vida da chave e rotação |
| Estado do verificador | `TrustState` | Âncora de confiança e `trust_epoch`, marca d'água por (`registry_id`, `trust_epoch`), documento em cache e validade do cache | Anti-rollback e frescor |

`VerificationResult` não é agregado; é calculado e não persiste estado de domínio. O fato é registrado pelo evento `VerificationCompleted`.

## 5. Invariantes de negócio
- **I-TR-01:** a sequência de cada publicação é maior que a anterior do mesmo `registry_id`.
- **I-TR-02:** `not_before < expires_at` para registro e entrada. A vigência do registro não excede o máximo configurado (valor inicial 24 horas, P-TR-01 em `specs/trust-verification/design.md`).
- **I-TR-03:** não existem duas entradas `ACTIVE` com o mesmo `NormalizedIdentifier` no mesmo registro.
- **I-TR-04:** uma entrada `REVOKED` não volta a `ACTIVE`. Reintroduzir o canal exige nova entrada e nova publicação auditada.
- **I-TR-05:** só uma chave `ACTIVE`, cuja vigência cubra `issued_at`, assina. O `key_id` do payload é o da chave usada.
- **I-TR-06:** `RECOGNIZED` exige, ao mesmo tempo: assinatura válida, chave na âncora e não revogada, schema válido, `not_before ≤ agora < expires_at` (com a tolerância de I-TR-16 apenas em `not_before`), validade dentro do máximo, sequência ≥ marca d'água sem equivocação, cache dentro do TTL, entrada `ACTIVE` vigente com correspondência exata.
- **I-TR-07:** qualquer verificação técnica que falhe ou não possa ser executada resulta em `UNABLE_TO_CONFIRM`. Nunca em `RECOGNIZED`, nunca em `NOT_RECOGNIZED`.
- **I-TR-08:** `NOT_RECOGNIZED` só é emitido com registro válido consultado. O texto associado nunca afirma fraude.
- **I-TR-09:** a marca d'água só aumenta. Sequência menor gera `ROLLBACK_DETECTED`; mesma sequência com hash diferente gera `SEQUENCE_CONFLICT`.
- **I-TR-10:** cache expirado nunca é apresentado como confirmação atual. A validade do cache é o menor valor entre o TTL configurado e `expires_at`.
- **I-TR-11:** correspondência só entre `NormalizedIdentifier` do mesmo tipo, por igualdade exata. Proibido substring, sufixo ou herança de subdomínio (ADR-0010).
- **I-TR-12:** nem o domínio nem o processo web recebem material de chave privada. A assinatura ocorre no Offline Signer e chega ao sistema por `SigningRequestPort` como assinatura submetida (ADR-0013).
- **I-TR-13:** publicação, alteração de confiança e rotação de chave exigem duas pessoas distintas, quem prepara e quem aprova (ADR-0014).
- **I-TR-14:** a aprovação vale apenas para o hash do conteúdo aprovado e expira no prazo configurado; conteúdo alterado ou assinatura sobre outros bytes é rejeitado.
- **I-TR-15:** a aplicação nunca estende `expires_at` nem reaproveita documento além dele. Só uma nova publicação assinada renova a validade.
- **I-TR-16:** a tolerância de relógio (valor inicial 60 s) se aplica a `not_before` e `issued_at`; `expires_at` é estrito.
- **I-TR-17:** `MESSAGE_TEXT` nunca recebe estado como um todo; cada identificador extraído recebe o seu. Sem identificador, o resultado é `UNABLE_TO_CONFIRM` com `NO_IDENTIFIER_FOUND`. O texto não é persistido.
- **I-TR-18:** `RECOGNIZED` de um `INSTITUTION_REFERENCE_CODE` afirma só que o código consta do registro, com seu rótulo e canais vinculados; não autentica a mensagem que o contém.
- **I-TR-19:** a marca d'água é mantida por (`registry_id`, `trust_epoch`); documentos de época diferente da âncora são rejeitados.
- **I-TR-20:** revogação emergencial com aprovação única só revoga; exige `incident_id` ativo e gera `EmergencyReview` obrigatória por outra pessoa.
- **I-TR-21:** "incidente ativo" é verificado somente na projeção local `trust_active_incidents`; Trust não chama Incident Response. Incidente ausente ou encerrado na projeção rejeita a via emergencial com `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`, retentável e sem efeito (ADR-0017).

## 6. Domain Services
- `IdentifierNormalizer`: aplica a política do ADR-0010 por tipo; usa `HostEncoderPort` para IDNA UTS #46. Falha resulta em `NORMALIZATION_FAILED`.
- `RegistryCanonicalizer`: monta os bytes assinados (prefixo de domínio + JCS) via `CanonicalizerPort`.
- `VerificationPolicy`: função pura que recebe os resultados de cada checagem e devolve `VerificationResult` conforme I-TR-06 a I-TR-08.
- `PublicationPolicy`: valida I-TR-01 a I-TR-05 antes de pedir assinatura.
- `KeyRotationPolicy`: valida a `KeyTransitionStatement` e a sobreposição de vigência entre chaves.
- `IdentifierExtractor`: extrai identificadores de `MESSAGE_TEXT` por regras determinísticas, sem rede (`specs/trust-verification/design.md` §3.1).
- `ApprovalPolicy`: valida I-TR-13, I-TR-14 e I-TR-20.

## 7. Repositories e Ports
| Port | Tipo | Responsabilidade |
|---|---|---|
| `RegistryRepository` | Repositório | Persistir `Registry` e documentos publicados |
| `SigningKeyRepository` | Repositório | Persistir chaves públicas e status |
| `TrustStateRepository` | Repositório | Persistir âncora, marca d'água e cache |
| `SigningRequestPort` | Saída | Exportar o pedido de assinatura e receber a assinatura submetida do Offline Signer; substitui a antiga `SigningPort` (ADR-0013) |
| `SignatureVerifierPort` | Saída | Verificar Ed25519 |
| `CanonicalizerPort` | Saída | JCS (RFC 8785) |
| `HostEncoderPort` | Saída | IDNA UTS #46 |
| `RegistryDistributionPort` | Saída | Disponibilizar documento assinado e âncoras para leitura pública |
| `ClockPort`, `AuditPort`, `EventPublisherPort` | Saída (Shared Kernel) | Tempo, auditoria encadeada (ADR-0012), eventos gravados na outbox na mesma transação (ADR-0015) |
| `RecognitionQuery` | Entrada (Open Host) | Consulta somente leitura de contratos e carteiras reconhecidos, usada por Transaction Intelligence |
| `RevocationCommands` | Entrada | Casos de uso de revogação chamados por Incident Response |
| `ActiveIncidentProjection` | Repositório (projeção) | Incidentes ativos conhecidos por Trust, alimentados por `IncidentDeclared` e `IncidentClosed`; usado só para validar a via emergencial (ADR-0017) |
| `IncidentLifecycleConsumer` | Entrada (eventos) | Aplica os eventos de incidente à projeção de forma idempotente |

## 8. Domain Events
| Evento | Dados mínimos | Observação |
|---|---|---|
| `RegistryPublished` | `registry_id`, `sequence`, `key_id`, `document_hash`, `not_before`, `expires_at` | Sem conteúdo integral das entradas |
| `ChannelRevoked` | `registry_id`, `entry_id`, `reason`, `incident_id?`, `previous_sequence`, `new_sequence` | Emitido após a publicação que efetiva a revogação |
| `SigningKeyRotated` | `old_key_id`, `new_key_id`, `transition_hash` | |
| `SigningKeyRevoked` | `key_id`, `reason`, `incident_id?` | |
| `VerificationCompleted` | `state`, `reason_codes`, `registry_version`, `channel_type` | Sem o identificador bruto, para minimizar dados |
| `RollbackDetected` | `registry_id`, `presented_sequence`, `high_water_mark` | Sinal de segurança; pode originar incidente manualmente |

Classificação do Lote 7 (Q-INT-2, `docs/architecture/context-map.md`): `RegistryPublished`, `ChannelRevoked`, `SigningKeyRotated`, `SigningKeyRevoked` e `RollbackDetected` são eventos de integração pela outbox; `VerificationCompleted` é contador agregado por estado, motivo e dia, sem registro individual. Trust também consome `IncidentDeclared` e `IncidentClosed` (ADR-0017).

## 9. Casos de uso
| ID | Caso de uso | Ator | Requisitos |
|---|---|---|---|
| UC-TR-01 | Verificar identificador (inclui `INSTITUTION_REFERENCE_CODE`) | Investidor (anônimo) | FR-TR-01 a 06, FR-TR-10 |
| UC-TR-02 | Preparar e submeter pedido de publicação | `OPERATOR` | I-TR-02, I-TR-03, FR-TR-11 |
| UC-TR-03 | Publicar registro (gerar pedido de assinatura, verificar assinatura submetida, distribuir) | Sistema, após UC-TR-11 e UC-TR-12 | I-TR-01 a 05, I-TR-12, FR-TR-13 |
| UC-TR-04 | Revogar entrada (normal ou emergencial) | `PUBLISHER`, ou pedido de Incident Response | FR-IR-03, I-TR-20 |
| UC-TR-05 | Rotacionar chave de assinatura | `KEY_CUSTODIAN` com aprovação dupla | `key-management.md`, FR-TR-11 |
| UC-TR-06 | Revogar chave (normal com aprovação dupla, ou emergencial) | `KEY_CUSTODIAN` | `key-management.md`, I-TR-20 |
| UC-TR-07 | Atualizar registro confiável (buscar, validar, avançar marca d'água) | Sistema | FR-TR-02, FR-TR-07 |
| UC-TR-08 | Obter registro público e âncoras | Qualquer cliente | ADR-0003 |
| UC-TR-09 | Consultar contratos e carteiras reconhecidos | Transaction Intelligence | Context Map |
| UC-TR-10 | Verificar texto de mensagem (`MESSAGE_TEXT`) | Investidor (anônimo) | FR-TR-08, FR-TR-09 |
| UC-TR-11 | Aprovar ou rejeitar pedido de publicação ou alteração de confiança | `PUBLISHER` (publicação) ou segundo `KEY_CUSTODIAN` (confiança e rotação), pessoa diferente do autor | FR-TR-11, I-TR-13, I-TR-14 |
| UC-TR-12 | Submeter assinatura do Offline Signer | `KEY_CUSTODIAN` | FR-TR-13, I-TR-12 |
| UC-TR-13 | Revisar revogação emergencial | `PUBLISHER` ou `KEY_CUSTODIAN` diferente do ator original | I-TR-20 |

## 10. Regras de autorização
Papéis definidos em `docs/architecture/context-map.md` (catálogo de papéis).
- UC-TR-01, UC-TR-08, UC-TR-10: público, com rate limiting e limite de payload. A resposta não lista entradas parecidas.
- UC-TR-02: `OPERATOR`.
- UC-TR-11: aprovação obrigatória por pessoa diferente do autor (ADR-0014). Ter os dois papéis não permite aprovar o próprio pedido.
- UC-TR-03: executado pelo sistema somente com pedido aprovado e assinatura válida submetida por `KEY_CUSTODIAN` (UC-TR-12).
- UC-TR-04: `PUBLISHER`. Via normal com aprovação dupla; via emergencial com aprovação única, `incident_id` ativo e revisão posterior (UC-TR-13).
- UC-TR-05 e UC-TR-06: `KEY_CUSTODIAN`, com aprovação dupla obrigatória, exceto revogação emergencial de chave.
- Pedidos vindos de Incident Response passam pela mesma checagem de papel; Trust não confia na checagem feita por outro contexto.
- Toda ação administrativa gera registro de auditoria (ADR-0012).

## 11. Tratamento de falhas
| Situação | `reason_code` | Estado |
|---|---|---|
| Correspondência exata, tudo válido | `EXACT_MATCH` | `RECOGNIZED` |
| Registro válido, sem correspondência | `NO_MATCH` | `NOT_RECOGNIZED` |
| Entrada presente mas revogada | `CHANNEL_REVOKED` | `NOT_RECOGNIZED` (decisão Q-TR-1) |
| Entrada presente fora da vigência individual | `ENTRY_EXPIRED`, `ENTRY_NOT_YET_VALID` | `NOT_RECOGNIZED` (decisão Q-TR-1) |
| Assinatura inválida ou payload alterado | `SIGNATURE_INVALID` | `UNABLE_TO_CONFIRM` |
| Chave fora da âncora ou da época, ou revogada | `KEY_UNKNOWN`, `KEY_REVOKED` | `UNABLE_TO_CONFIRM` |
| Registro expirado ou ainda não vigente | `REGISTRY_EXPIRED`, `REGISTRY_NOT_YET_VALID` | `UNABLE_TO_CONFIRM` |
| Validade do registro acima do máximo | `VALIDITY_TOO_LONG` | `UNABLE_TO_CONFIRM` |
| `issued_at` além da tolerância de relógio | `CLOCK_SKEW_DETECTED` | `UNABLE_TO_CONFIRM` |
| `MESSAGE_TEXT` sem identificador reconhecível | `NO_IDENTIFIER_FOUND` | `UNABLE_TO_CONFIRM` (não indica fraude) |
| Rollback ou equivocação | `ROLLBACK_DETECTED`, `SEQUENCE_CONFLICT` | `UNABLE_TO_CONFIRM` |
| Schema inválido ou revogação inconsistente | `SCHEMA_INVALID`, `REVOCATION_STATE_INCONSISTENT` | `UNABLE_TO_CONFIRM` |
| Cache expirado sem atualização possível | `CACHE_EXPIRED` | `UNABLE_TO_CONFIRM` |
| Registro indisponível ou timeout | `REGISTRY_UNAVAILABLE`, `TIMEOUT` | `UNABLE_TO_CONFIRM` |
| Entrada inválida, esquema não suportado, `userinfo` | `INPUT_INVALID`, `UNSUPPORTED_SCHEME`, `USERINFO_PRESENT`, `NORMALIZATION_FAILED` | `UNABLE_TO_CONFIRM` |
| Sinal adicional sem mudar o estado | `LOOKALIKE_SUSPECTED`, `MIXED_SCRIPT`, `SCHEME_ASSUMED`, `IDENTIFIERS_TRUNCATED`, `CODE_CHANNEL_MISMATCH` | Mantém o estado calculado |

Erros de operações administrativas (não são estados de verificação): `SAME_PERSON_APPROVAL`, `APPROVAL_EXPIRED`, `APPROVED_CONTENT_CHANGED`, `SIGNATURE_REJECTED`, `EMERGENCY_REQUIRES_INCIDENT`, `EMERGENCY_REVOKE_ONLY`, `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED` (retentável; Lote 7).

Falha na assinatura durante publicação aborta a publicação sem alterar sequência. Falha de distribuição deixa a versão anterior em vigor e é reportada ao operador.

## 12. Critérios de aceite (planned)
- **AC-TR-01:** registro válido e entrada `ACTIVE` exata geram `RECOGNIZED` com `EXACT_MATCH`, `registry_version` e `checked_at`.
- **AC-TR-02:** entrada ausente em registro válido gera `NOT_RECOGNIZED` e orientação de confirmação independente, sem palavras de fraude.
- **AC-TR-03:** cada linha `UNABLE_TO_CONFIRM` da tabela do item 11 tem teste que comprova que não gera `RECOGNIZED` nem `NOT_RECOGNIZED`.
- **AC-TR-04:** sequência menor que a marca d'água é rejeitada e a marca d'água não muda.
- **AC-TR-05:** publicação incrementa a sequência, assina com chave `ACTIVE` e emite `RegistryPublished`.
- **AC-TR-06:** revogação registra ator, motivo, sequência anterior e nova (critério de aceite de `specs/incident-response/requirements.md`) e emite `ChannelRevoked` só após publicação.
- **AC-TR-07:** lookalike, subdomínio, porta, ponto final, IDN/punycode e `userinfo` seguem a política do ADR-0010 com vetores de teste.
- **AC-TR-08:** nenhum artefato de frontend, log ou evento contém chave privada.
- **AC-TR-09:** rotação aceita a nova chave só com `KeyTransitionStatement` válida assinada pela chave anterior e aprovação dupla.
- **AC-TR-10:** `MESSAGE_TEXT` com identificadores retorna um resultado por identificador e nenhum estado para a mensagem inteira; o texto não aparece em logs, eventos ou banco.
- **AC-TR-11:** `MESSAGE_TEXT` sem identificador retorna `UNABLE_TO_CONFIRM` com `NO_IDENTIFIER_FOUND` e texto sem palavras de fraude.
- **AC-TR-12:** `INSTITUTION_REFERENCE_CODE` reconhecido retorna `display_label` e canais vinculados; revogado ou expirado retorna `NOT_RECOGNIZED`; formato inválido retorna `UNABLE_TO_CONFIRM`.
- **AC-TR-13:** a mesma pessoa não consegue aprovar o próprio pedido (`SAME_PERSON_APPROVAL`); conteúdo alterado após aprovação é rejeitado.
- **AC-TR-14:** revogação emergencial sem `incident_id` é rejeitada; com `incident_id`, só revoga e cria `EmergencyReview`.
- **AC-TR-15:** documento com validade acima do máximo configurado é rejeitado (`VALIDITY_TOO_LONG`).
- **AC-TR-16:** com cache expirado e atualização indisponível, a verificação retorna `UNABLE_TO_CONFIRM` com `CACHE_EXPIRED`.
- **AC-TR-17:** a configuração, a imagem e o processo do backend não contêm a chave privada do registro; publicação só ocorre com assinatura submetida e verificada.
- **AC-TR-18:** documento com `not_before` até 60 s no futuro é aceito; acima disso é rejeitado; `expires_at` é estrito.
- **AC-TR-19:** revogação emergencial com incidente ausente ou encerrado na projeção é rejeitada com `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED` sem nenhum efeito; após o evento `IncidentDeclared` ser aplicado, a retentativa com a mesma chave de idempotência é aceita; evento duplicado não altera a projeção.

## 13. Integrações
- **Transaction Intelligence:** consome `RecognitionQuery` (Customer/Supplier; Trust fornece). Transaction Intelligence traduz o resultado na própria linguagem por ACL.
- **Incident Response:** chama `RevocationCommands` (Customer/Supplier) e recebe `ChannelRevoked` e `SigningKeyRevoked` para confirmar ações.
- **Clientes externos e navegador:** documento assinado e âncoras como Open Host Service com Published Language versionada por `schema_version`.
- **Lina:** recebe `state` e `reason_codes` em DTO de explicação; não consulta o registro.

## Questões abertas
Decididas em 2026-11-28 (detalhes em `docs/architecture/decision-register.md`):
- **Q-TR-1 (decidida):** entrada revogada ou fora da vigência individual gera `NOT_RECOGNIZED`; registro expirado ou assinatura inválida gera `UNABLE_TO_CONFIRM`. Nota de esclarecimento no ADR-0009.
- **Q-TR-2 (decidida):** validade máxima inicial de 24 horas e cache de 5 minutos, configuráveis e sujeitos a teste.
- **Q-TR-3 (decidida):** aprovação dupla obrigatória para publicação, alteração de confiança e rotação; revogação emergencial com aprovação única e revisão posterior (ADR-0014).

Ainda abertas: Q-TR-4 e Q-TR-5 em `specs/trust-verification/design.md` §14.
