# Design — Trust Verification

- Status: **planned**. Nada deste documento está implementado. Parâmetros são valores iniciais de projeto, não garantias de segurança; cada um precisa de teste antes de ser declarado efetivo.
- Requisitos: `specs/trust-verification/requirements.md` (FR-TR-01 a FR-TR-14).
- Domínio: `docs/domain/trust-identity.md` (UC-TR, I-TR, AC-TR, tabela de `reason_codes`).
- Decisões: ADR-0003, ADR-0009 (com nota de 2026-11-28), ADR-0010, ADR-0011, ADR-0012, ADR-0013, ADR-0014, ADR-0015; registro de decisões em `docs/architecture/decision-register.md`.
- Sequências: `docs/architecture/sequences.md` SQ-01 a SQ-06 e SQ-09. Chaves: `docs/security/key-management.md`. Ameaças: `docs/security/threat-model.md` T-01 a T-08, T-11, T-12, T-18 a T-21, T-25 a T-27.

## 1. Rastreabilidade
| Requisito | Casos de uso | Invariantes | ADR | Critérios de aceite |
|---|---|---|---|---|
| FR-TR-01 assinatura antes de confiar | UC-TR-07 | I-TR-06 | ADR-0003, ADR-0010 | AC-TR-03 |
| FR-TR-02 schema, vigência, sequência, revogação | UC-TR-07 | I-TR-02, I-TR-09, I-TR-10, I-TR-19 | ADR-0003 | AC-TR-03, AC-TR-04 |
| FR-TR-03 três estados | UC-TR-01, UC-TR-10 | I-TR-06 a I-TR-08 | ADR-0009 | AC-TR-01 a AC-TR-03 |
| FR-TR-04 `reason_codes`, versão, horário | UC-TR-01 | I-TR-06 | ADR-0009 | AC-TR-01 |
| FR-TR-05 sem substring | UC-TR-01 | I-TR-11 | ADR-0010 | AC-TR-07 |
| FR-TR-06 confirmação independente | UC-TR-01, UC-TR-10 | I-TR-08 | ADR-0009 | AC-TR-02 |
| FR-TR-07 cliente rejeita inválido, expirado, rollback | UC-TR-07 | I-TR-06, I-TR-09 | ADR-0003 | AC-TR-03, AC-TR-04 |
| FR-TR-08 `MESSAGE_TEXT` | UC-TR-10 | I-TR-17 | ADR-0009 (nota) | AC-TR-10, AC-TR-11 |
| FR-TR-09 `NO_IDENTIFIER_FOUND` | UC-TR-10 | I-TR-17 | ADR-0009 (nota) | AC-TR-11 |
| FR-TR-10 `INSTITUTION_REFERENCE_CODE` | UC-TR-01 | I-TR-18 | ADR-0009 (nota), ADR-0010 | AC-TR-12 |
| FR-TR-11 aprovação dupla | UC-TR-02, UC-TR-11, UC-TR-05, UC-TR-13 | I-TR-13, I-TR-14 | ADR-0014 | AC-TR-13, AC-TR-14 |
| FR-TR-12 validade máxima e TTL | UC-TR-03, UC-TR-07 | I-TR-02, I-TR-10, I-TR-15 | ADR-0009 (nota) | AC-TR-15, AC-TR-16 |
| FR-TR-13 chave fora do processo web | UC-TR-03, UC-TR-12 | I-TR-12 | ADR-0013 | AC-TR-08, AC-TR-17 |
| FR-TR-14 tolerância de relógio | UC-TR-07 | I-TR-16 | ADR-0009 (nota) | AC-TR-18 |

## 2. Parâmetros iniciais
| ID | Parâmetro | Valor inicial | Origem | Onde é aplicado | Teste previsto |
|---|---|---|---|---|---|
| P-TR-01 | Validade máxima do registro (`expires_at − not_before`) | 24 h | Decisão Q-TR-2 | Offline Signer, `PublicationPolicy`, verificador | Documento com 24 h + 1 s é rejeitado (`VALIDITY_TOO_LONG`) |
| P-TR-02 | TTL do cache do documento aceito | 5 min | Decisão Q-TR-2 | `TrustState` | Com relógio injetado, 5 min + 1 s exige atualização |
| P-TR-03 | Tolerância de relógio | 60 s | Decisão Q-TM-2 | Somente `not_before` e `issued_at` (§6) | Limites −60 s e −61 s |
| P-TR-04 | Tamanho máximo de URL | 2048 caracteres | ADR-0010 | Validação de entrada | Limite exato |
| P-TR-05 | Tamanho máximo de `MESSAGE_TEXT` | 10 000 caracteres | Proposta | Validação de entrada | Limite exato |
| P-TR-06 | Identificadores verificados por mensagem | 20 | Proposta | `IdentifierExtractor` | 21 identificadores geram `IDENTIFIERS_TRUNCATED` |
| P-TR-07 | Comprimento do código de referência normalizado | 6 a 32 | Proposta | Normalização | Limites 5, 6, 32, 33 |
| P-TR-08 | Prazo de uma aprovação até a assinatura | 8 h | Proposta | `ApprovalPolicy` | Assinatura após o prazo é rejeitada |
| P-TR-09 | Prazo da revisão posterior de revogação emergencial | 24 h | Proposta | Incident Response e auditoria | Revisão vencida aparece como pendência |
| P-TR-10 | Intervalo planejado de rotação de chave | 90 dias | Proposta | Procedimento (`key-management.md`) | Revisão de procedimento |
| P-TR-11 | Rate limit da verificação pública | 30 requisições por minuto por IP | Proposta | Middleware, instância única | 31ª requisição recebe 429 |

Todos os parâmetros são configuráveis, documentados no README da implementação e cobertos por teste. Os valores marcados como "Proposta" aguardam aprovação.

## 3. Modalidades de entrada
| `input_type` | Exemplo de uso | Normalização | Resultado |
|---|---|---|---|
| `URL_ORIGIN` | Link recebido | ADR-0010, URLs | Estado por identificador |
| `DOMAIN` | Domínio digitado | ADR-0010, host | Estado por identificador |
| `EMAIL` | Remetente | ADR-0010, e-mail | Estado por identificador |
| `PHONE_TEST` | Telefone sintético | E.164 | Estado por identificador |
| `WALLET` | Endereço EVM | EIP-55 + chain ID | Estado por identificador |
| `INSTITUTION_REFERENCE_CODE` | Código citado na comunicação | §3.2 | Estado por identificador e metadados do código |
| `MESSAGE_TEXT` | Texto integral ou parcial colado | Extração (§3.1), depois a normalização de cada tipo | Lista de resultados individuais; nunca estado para a mensagem inteira |

### 3.1 `MESSAGE_TEXT` e `IdentifierExtractor`
Regras do extrator (determinístico, sem rede, sem LLM, ADR-0008):
1. Rejeitar texto acima de P-TR-05 (`INPUT_INVALID`).
2. Extrair, na ordem em que aparecem:
   - URLs com esquema `http://` ou `https://`;
   - hosts iniciados por `www.` sem esquema, tratados como `https` com o motivo adicional `SCHEME_ASSUMED`;
   - endereços de e-mail;
   - telefones em formato E.164 (iniciados por `+`);
   - endereços EVM `0x` com 40 dígitos hexadecimais;
   - códigos de referência que começam com um prefixo declarado no registro vigente (`code_prefixes`, §4).
3. Remover duplicatas após a normalização.
4. Verificar no máximo P-TR-06 identificadores; acima disso, adicionar `IDENTIFIERS_TRUNCATED` à resposta.
5. Não abrir links, não resolver DNS, não seguir redirecionamentos, não "desarmar" texto ofuscado (`hxxp`, `[.]`). Texto ofuscado não é extraído; isso é uma limitação documentada.
6. Passar cada candidato bruto ao `IdentifierNormalizer`; não normalizar dentro do extrator.

Resultado:
- Nenhum identificador encontrado: `state = UNABLE_TO_CONFIRM`, `reason_codes = [NO_IDENTIFIER_FOUND]`. Ausência de identificador não indica fraude.
- Um ou mais identificadores: lista `items[]` com o resultado individual de cada um. Não há estado agregado da mensagem.
- Coerência de código e canal: se um código `RECOGNIZED` e um canal aparecem na mesma mensagem, e o canal não está entre os canais vinculados ao código, o item do código recebe o motivo adicional `CODE_CHANNEL_MISMATCH`.
- O texto não é persistido, registrado em log nem incluído em eventos (I-TR-17, threat model T-20).

### 3.2 `INSTITUTION_REFERENCE_CODE`
- Entrada do registro do tipo `INSTITUTION_REFERENCE_CODE` contém: código normalizado, `display_label` (por exemplo, "Comunicado de atualização cadastral, novembro de 2026"), `bound_channels` (lista de `entry_id` de canais autorizados a citar o código) e vigência individual.
- Normalização: Unicode NFKC, remoção de espaços e hífens usados como separador, maiúsculas, conjunto final `[A-Z0-9]`, comprimento P-TR-07. Fora disso: `INPUT_INVALID`.
- `RECOGNIZED` retorna `display_label` e os canais vinculados para o usuário comparar com a mensagem recebida.
- Os códigos fazem parte do registro público. Um código válido pode ser copiado para uma mensagem falsa; por isso `RECOGNIZED` de um código nunca autentica a mensagem (I-TR-18). Os textos de interface devem dizer isso.

Sequências: SQ-02 (mensagem) e SQ-09 (código) em `docs/architecture/sequences.md`.

## 4. Documento do registro (schema v1)
Campos do payload assinado; serialização JCS e prefixo `VERITY-REGISTRY-v1` (ADR-0010).

| Campo | Tipo | Regra |
|---|---|---|
| `schema_version` | string | `"1"` |
| `registry_id` | string | Identificador estável |
| `trust_epoch` | inteiro | Época da âncora de confiança (§6.3) |
| `sequence` | inteiro | Maior que a última publicada (I-TR-01) |
| `issued_at`, `not_before`, `expires_at` | RFC 3339 UTC | `expires_at − not_before ≤ P-TR-01` |
| `key_id` | string | Chave `ACTIVE` na época |
| `previous_document_hash` | string hex | Hash do documento anterior; vazio só na primeira publicação |
| `code_prefixes` | lista de strings | Prefixos de códigos de referência válidos |
| `entries` | lista | `entry_id`, `channel_type`, `normalized_value`, `status`, `not_before`, `expires_at`, `display_label`, `bound_channels` (somente códigos), `chain_id` (somente carteiras) |

O documento distribuído é `{payload, signature, key_id}`. Inteiros acima de 2^53 − 1 não são usados; valores grandes viram string (ADR-0010).

## 5. Âncoras de confiança
- Conjunto publicado separadamente: `trust_epoch`, chaves públicas com `key_id`, status e vigência, declarações de transição e de revogação.
- **Bootstrap:** a época e as chaves públicas atuais são fixadas no build do frontend e publicadas em canal independente. O backend lê as âncoras de configuração, não do banco editável pela interface.
- **Verificação autoritativa no backend** (decisão Q-ARCH-4). O navegador pode verificar a assinatura de forma complementar quando detectar suporte a Ed25519; se não houver suporte, mostra apenas o resultado do backend e não indica verificação local.

## 6. Validação do documento
Ordem obrigatória. A primeira falha encerra a validação e define o motivo.

| Passo | Checagem | Falha |
|---|---|---|
| 1 | Obter documento dentro do timeout | `REGISTRY_UNAVAILABLE`, `TIMEOUT` |
| 2 | Estrutura e `schema_version` conhecida | `SCHEMA_INVALID` |
| 3 | `trust_epoch` igual à época da âncora; `key_id` pertence à época | `KEY_UNKNOWN` |
| 4 | Chave não revogada | `KEY_REVOKED` |
| 5 | Assinatura Ed25519 sobre prefixo + JCS do payload | `SIGNATURE_INVALID` |
| 6 | `expires_at − not_before ≤ P-TR-01` | `VALIDITY_TOO_LONG` |
| 7 | `issued_at ≤ agora + P-TR-03` | `CLOCK_SKEW_DETECTED` |
| 8 | `agora ≥ not_before − P-TR-03` | `REGISTRY_NOT_YET_VALID` |
| 9 | `agora < expires_at`, **sem tolerância** | `REGISTRY_EXPIRED` |
| 10 | `sequence ≥` marca d'água da época | `ROLLBACK_DETECTED` |
| 11 | Mesma `sequence` com hash diferente | `SEQUENCE_CONFLICT` |
| 12 | Entradas consistentes (sem duplicata `ACTIVE`, revogações coerentes, `bound_channels` existentes) | `REVOCATION_STATE_INCONSISTENT`, `SCHEMA_INVALID` |

Nenhum campo do payload é usado para decisão antes do passo 5, exceto `trust_epoch` e `key_id` para selecionar a chave.

### 6.1 Frescor e cache
- Documento aceito é cacheado até `min(aceito_em + P-TR-02, expires_at)`.
- Expirado o cache, a próxima verificação tenta atualizar. Se a atualização falhar, a verificação retorna `UNABLE_TO_CONFIRM` com `CACHE_EXPIRED`.
- A aplicação nunca estende `expires_at`, nunca reassina e nunca considera válido um documento além do seu `expires_at` (I-TR-15). Só uma nova publicação assinada no Offline Signer renova a validade.
- No backend, a publicação local invalida o cache imediatamente.

### 6.2 Relógio
- Tolerância P-TR-03 só em `not_before` e `issued_at`, para aceitar emissores com relógio levemente adiantado.
- `expires_at` é estrito: aplicar tolerância estenderia a validade, o que a decisão Q-TR-2 proíbe.
- O relógio do servidor deve ser sincronizado; isso é premissa operacional e não é verificado pela aplicação (threat model T-25).

### 6.3 Anti-rollback e épocas
- A marca d'água é mantida por (`registry_id`, `trust_epoch`) e só aumenta (I-TR-09, I-TR-19).
- Risco tratado: um atacante com a chave comprometida pode publicar um documento com `sequence` muito alta. Sem épocas, a marca d'água subiria e documentos legítimos posteriores seriam rejeitados como rollback.
- Recuperação: uma nova âncora com `trust_epoch + 1`, distribuída por canal independente (`key-management.md`, Recuperação), reinicia a marca d'água para a nova época. Documentos de épocas anteriores passam a ser rejeitados (`KEY_UNKNOWN`).
- Risco residual: um verificador sem histórico (primeiro acesso) aceita qualquer documento válido e não expirado da época atual. A janela de replay para ele é limitada por P-TR-01 (até 24 h).

## 7. Decisão do estado
Mapeamento completo de `reason_codes` em `docs/domain/trust-identity.md` §11. Resumo:

| Condição | Estado |
|---|---|
| Validação §6 falha em qualquer passo, ou cache expirado sem atualização | `UNABLE_TO_CONFIRM` |
| Entrada inválida ou não normalizável | `UNABLE_TO_CONFIRM` |
| `MESSAGE_TEXT` sem identificadores | `UNABLE_TO_CONFIRM` (`NO_IDENTIFIER_FOUND`) |
| Documento válido, entrada `ACTIVE` vigente com correspondência exata | `RECOGNIZED` (`EXACT_MATCH`) |
| Documento válido, entrada presente mas revogada ou fora da vigência individual | `NOT_RECOGNIZED` (`CHANNEL_REVOKED`, `ENTRY_EXPIRED`, `ENTRY_NOT_YET_VALID`) |
| Documento válido, sem entrada | `NOT_RECOGNIZED` (`NO_MATCH`) |

Qualquer exceção não prevista no caminho de verificação resulta em `UNABLE_TO_CONFIRM` (I-TR-07).

## 8. Publicação com aprovação dupla
Estados do pedido de publicação (entidade `PublicationRequest` no agregado `Registry`):

`DRAFT → SUBMITTED → APPROVED → SIGNING_REQUESTED → PUBLISHED`, com saídas `REJECTED` (pelo aprovador), `APPROVAL_EXPIRED` (P-TR-08) e `SIGNATURE_REJECTED` (assinatura inválida; volta a `APPROVED` se ainda no prazo).

| Etapa | Ator | Regra | Auditoria |
|---|---|---|---|
| Preparar e submeter | `OPERATOR` | Rascunho validado por `PublicationPolicy` | Autor, horário, hash do rascunho |
| Aprovar | `PUBLISHER`, pessoa diferente do autor | Aprovação vinculada ao hash dos bytes canônicos | Aprovador, horário, `sequence`, hash |
| Gerar pedido de assinatura | Sistema | Bytes canônicos idênticos aos aprovados | Hash do pedido |
| Assinar | `KEY_CUSTODIAN` no Offline Signer | Verificações do signer (`key-management.md`) | — (fora do sistema) |
| Submeter assinatura | `KEY_CUSTODIAN` | Assinatura verificada com a chave pública; hash igual ao aprovado | Custodiante, horário, `key_id` |
| Publicar | Sistema | Grava documento imutável, gera artefato público, evento via outbox | `sequence`, hash, checkpoint ADR-0012 |

Alteração de confiança e rotação de chave seguem o mesmo padrão com uma declaração no lugar do registro (ADR-0014). Sequências SQ-05 e SQ-06.

## 9. Revogação
- **Normal:** a entrada é marcada `REVOKED` num novo pedido de publicação, que segue o §8 com aprovação dupla. A revogação só vale para verificadores depois da nova `sequence` aceita.
- **Emergencial:** com `incident_id` ativo **na projeção local de incidentes** (ADR-0017; sem chamada a Incident Response; ausente ou encerrado gera `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`, retentável e sem efeito), um `PUBLISHER` cria e aprova sozinho um pedido que **só revoga** entradas. O pedido segue para assinatura no Offline Signer. A auditoria marca a ação como emergencial e uma revisão posterior por outra pessoa é criada com prazo P-TR-09 (ADR-0014).
- **Revogação de chave:** declaração de revogação assinada no Offline Signer (`key-management.md`). Em emergência, aprovação única por `KEY_CUSTODIAN` com revisão posterior.
- **Tempo de propagação esperado:** no backend, imediato após a publicação; em verificadores externos, até P-TR-02 após a publicação, se estiverem conectados. Isso é estimativa de projeto, não medição.

## 10. API (esboço; contrato completo no Lote 8)
| Método e rota | Caso de uso | Autenticação |
|---|---|---|
| `POST /api/v1/verifications` | UC-TR-01 (todos os `input_type` exceto `MESSAGE_TEXT`) | Pública, P-TR-11 |
| `POST /api/v1/verifications/message` | UC-TR-10 | Pública, P-TR-11 |
| `GET /api/v1/registry/current` | UC-TR-08 | Pública |
| `GET /api/v1/registry/trust-anchors` | UC-TR-08 | Pública |
| `POST /api/v1/admin/registry/publication-requests` | UC-TR-02 | `OPERATOR` |
| `POST /api/v1/admin/registry/publication-requests/{id}/approve` | UC-TR-11 | `PUBLISHER`, diferente do autor |
| `GET /api/v1/admin/registry/publication-requests/{id}/signing-request` | UC-TR-03 | `KEY_CUSTODIAN` |
| `POST /api/v1/admin/registry/publication-requests/{id}/signature` | UC-TR-12 | `KEY_CUSTODIAN` |
| `POST /api/v1/admin/registry/entries/{id}/revoke` | UC-TR-04 | `PUBLISHER`; via emergencial exige `incident_id` |
| `POST /api/v1/admin/keys/transitions` e `/revocations` | UC-TR-05, UC-TR-06 | `KEY_CUSTODIAN` com aprovação dupla (exceto emergência) |
| `POST /api/v1/admin/registry/emergency-reviews/{id}` | UC-TR-13 | `PUBLISHER` ou `KEY_CUSTODIAN` diferente do ator original |

Rotas administrativas exigem sessão (ADR-0011) e CSRF. Resposta de verificação: `state`, `reason_codes`, `registry_version` (`trust_epoch` e `sequence`), `checked_at`, `next_safe_action` e, para códigos, `display_label` e canais vinculados.

## 11. Auditoria e eventos
- Auditados (ADR-0012): submissão, aprovação, rejeição, expiração de aprovação, pedido de assinatura, submissão de assinatura (aceita ou rejeitada), publicação, revogação (normal ou emergencial), revisão emergencial, alterações de confiança, rotação, rejeição de documento por rollback ou conflito.
- Verificações públicas não são auditadas individualmente; geram apenas contadores por estado e motivo, sem o identificador.
- Eventos `RegistryPublished`, `ChannelRevoked`, `SigningKeyRotated`, `SigningKeyRevoked` e `RollbackDetected` saem pela outbox (ADR-0015).

## 12. Testes planejados
| Grupo | Casos | Critérios |
|---|---|---|
| Vetores de canonicalização e assinatura | Payload, bytes JCS em hex, chave pública, assinatura; caso alterado em um byte | AC-TR-03, AC-TR-17 |
| Validação do documento | Uma falha por passo do §6, mais o caso válido | AC-TR-03, AC-TR-04, AC-TR-15, AC-TR-18 |
| Cache | Antes e depois de P-TR-02; falha de atualização com cache expirado | AC-TR-16 |
| Estados | Tabela do §7, uma linha por motivo | AC-TR-01 a AC-TR-03 |
| Normalização | IDN/punycode, lookalike, subdomínio, porta, ponto final, `userinfo`, esquema `http` | AC-TR-07 |
| Mensagem | Sem identificador, um, vários, duplicados, acima do limite, texto ofuscado, código com canal incoerente | AC-TR-10, AC-TR-11 |
| Código de referência | Válido, revogado, expirado, formato inválido, sem prefixo declarado | AC-TR-12 |
| Aprovação dupla | Mesmo autor aprovando, conteúdo alterado após aprovação, aprovação expirada | AC-TR-13, AC-TR-14 |
| Emergência | Revogação sem `incident_id`, via emergencial tentando adicionar entrada, revisão pendente | AC-TR-14 |
| Chave fora do processo web | Varredura do build, imagem e configuração do backend sem chave privada | AC-TR-08, AC-TR-17 |
| Épocas | Documento de época anterior; marca d'água reiniciada na nova época | AC-TR-04 |

Métricas de verdadeiro e falso positivo e negativo seguem `docs/testing/test-strategy.md`.

## 13. Riscos residuais
- Verificador sem histórico aceita replay dentro de até 24 h (§6.3).
- Cerimônia de assinatura no mínimo diária com duas pessoas; se não ocorrer, o serviço falha para `UNABLE_TO_CONFIRM`.
- Códigos de referência são públicos e podem ser reutilizados em mensagens falsas.
- Estação do custodiante comprometida (T-01).
- Relógio do servidor dessincronizado além de P-TR-03 (T-25).

## 14. Questões abertas
- **Q-TR-4:** renovação do registro sem mudança de conteúdo exige aprovação dupla a cada vez (regra atual do ADR-0014) ou pode ter aprovação única quando o hash das entradas for idêntico ao da última versão aprovada em dupla?
- **Q-TR-5:** aprovar os valores propostos P-TR-05 a P-TR-11.
- **Q-KM-1:** onde fica a chave de checkpoint de auditoria (ADR-0012), dado que checkpoints são frequentes e o Offline Signer é manual (`key-management.md`).
