# Design — Incident Response

- Status: **planned**. Nada deste documento está implementado. O playbook de 30 minutos é um **objetivo operacional**; nenhum tempo foi demonstrado. Só resultados de exercícios executados e registrados podem ser citados como medição.
- Requisitos: `specs/incident-response/requirements.md` (FR-IR-01 a FR-IR-14).
- Fechamento do Lote 6 (2026-11-28): decisões Q-IR-2 a Q-IR-6 consolidadas em §4.1, §6.1, §10 e §10.1. Sequência da aceitação de risco: SQ-12. Controles: SC-40 e SC-41.
- Domínio: `docs/domain/incident-response.md` (UC-IR, I-IR, AC-IR).
- Decisões: ADR-0012 (com nota), ADR-0014, ADR-0015; `docs/architecture/decision-register.md`.
- Integrações: `specs/trust-verification/design.md` §8 e §9 (revogação e publicação), `docs/security/key-management.md` §9 e §10 (revogação e recuperação de chave), `specs/security-lab/design.md` (papéis, auditoria, evidências).
- Sequências: `docs/architecture/sequences.md` SQ-08 e SQ-11. Ameaças: `docs/security/threat-model.md` T-27, T-44 a T-49. Controles: `docs/security/security-controls.md` SC-06, SC-34 a SC-39.

Princípios deste design:
1. **Responsáveis e critérios de encerramento.** Todo sinal recebido tem dono e decisão registrada; todo incidente tem comandante, ações com responsáveis e critérios de conclusão verificáveis.
2. **Revogação verificável.** Revogação crítica só conta como concluída depois da confirmação de Trust e de uma verificação independente do resultado. O incidente não encerra com revogação apenas solicitada.
3. **Evidências sobrevivem ao incidente.** Preservação com hash, cadeia de custódia, retenção após o encerramento e ancoragem na auditoria assinada.

## 1. Rastreabilidade
| Requisito | Casos de uso | Invariantes | Decisão | Critérios de aceite |
|---|---|---|---|---|
| FR-IR-01 criar incidente | UC-IR-01 | I-IR-01 | — | AC-IR-01 |
| FR-IR-02 timeline append-only | UC-IR-04 | I-IR-03 | ADR-0012 | AC-IR-05 |
| FR-IR-03 papel para revogação | UC-IR-05 | I-IR-05 | ADR-0014 | AC-IR-01, AC-IR-02 |
| FR-IR-04 roteiro P0 a P3 | UC-IR-03, UC-IR-10 | I-IR-10 | — | AC-IR-06 |
| FR-IR-05 canal independente | UC-IR-07 | I-IR-11 | — | AC-IR-07 |
| FR-IR-06 evidência mínima | UC-IR-06 | I-IR-09 | — | AC-IR-12 |
| FR-IR-07 sinal com dono e decisão | UC-IR-12, UC-IR-13 | I-IR-12 | — | AC-IR-09 |
| FR-IR-08 revogação verificável e bloqueio de encerramento | UC-IR-05, UC-IR-14, UC-IR-09 | I-IR-04, I-IR-13, I-IR-14 | ADR-0014, ADR-0015 | AC-IR-04, AC-IR-10, AC-IR-11 |
| FR-IR-09 cadeia de custódia e retenção | UC-IR-06, UC-IR-15 | I-IR-15, I-IR-16 | ADR-0012 | AC-IR-12, AC-IR-13 |
| FR-IR-10 tempos medidos contra metas | UC-IR-10, UC-IR-09 | I-IR-10 | — | AC-IR-14 |
| FR-IR-11 encerramento com critérios completos | UC-IR-09, UC-IR-16 | I-IR-07, I-IR-17 | ADR-0012, ADR-0014 | AC-IR-08, AC-IR-15 |
| FR-IR-12 aceitação excepcional de risco | UC-IR-17, UC-IR-09 | I-IR-18 | Q-IR-2 | AC-IR-16, AC-IR-17 |
| FR-IR-13 falso alarme com confirmação independente | UC-IR-18, UC-IR-09 | I-IR-19 | Q-IR-3 | AC-IR-18 |
| FR-IR-14 equipe mínima e segregação de papéis | UC-IR-02, UC-IR-09 | I-IR-20 | Q-IR-6 | AC-IR-19 |

## 2. Parâmetros iniciais
| ID | Parâmetro | Valor inicial | Origem |
|---|---|---|---|
| P-IR-01 | Prazo para triagem de um sinal | 15 min a partir do registro | Aprovado como valor inicial (Q-IR-4) |
| P-IR-02 | Atraso que dispara sugestão de escalonamento | 5 min além do tempo-alvo da ação | Aprovado como valor inicial (Q-IR-4) |
| P-IR-03 | Verificação pós-revogação | Tentativa a cada 30 s, por até 10 min após a publicação | Aprovado como valor inicial (Q-IR-4), alinhada a P-TR-02 |
| P-IR-04 | Revisão pós-incidente | Até 5 dias após o encerramento | Aprovado como valor inicial (Q-IR-4) |
| P-IR-05 | Arquivo de evidência | Mesmo limite e tipos de P-SEC-10 | `specs/security-lab/design.md` |
| P-IR-06 | Retenção de evidências e timeline | Durante o projeto; sem exclusão no encerramento | Aprovado como valor inicial (Q-IR-4), alinhada à F.4 de `specs/security-lab/design.md` |

Todos configuráveis, documentados e sujeitos a teste; não são garantias. P-IR-01 a P-IR-06 foram aprovados em 2026-11-28 como valores iniciais de projeto (Q-IR-4) e devem ser validados em exercícios registrados; P-IR-05 herda P-SEC-10.

## 3. Sinais, detecção e triagem
Um alerta ou relato não é um incidente. Ele vira um **sinal** (`IncidentSignal`) com dono e decisão obrigatória.

| Origem | Exemplo | Quem registra |
|---|---|---|
| `USER_REPORT` | Investidor relata mensagem suspeita por canal oficial (fora da VERITY no MVP) | `INCIDENT_RESPONDER` |
| `OPERATOR` | Operador percebe canal oficial sob controle de terceiros | `INCIDENT_RESPONDER` |
| `SECURITY_FINDING` | `SecurityFindingRecorded` de Security Assurance | Sistema cria o sinal; `INCIDENT_RESPONDER` assume |
| `ROLLBACK_SIGNAL` | `RollbackDetected` de Trust | Sistema cria o sinal; `INCIDENT_RESPONDER` assume |

Ciclo do sinal: `RECEIVED → ASSIGNED → TRIAGED`, com decisão `DECLARED` (vira incidente), `DISMISSED` (com justificativa) ou `MERGED` (anexado a incidente existente).

Regras:
- Todo sinal recebe dono ao ser registrado; sinais criados pelo sistema ficam visíveis como "sem dono" até alguém assumir.
- Triagem dentro de P-IR-01; sinais vencidos aparecem destacados no painel e sugerem escalonamento.
- `DISMISSED` exige justificativa; o registro permanece na auditoria.
- Canal público de relato dentro da VERITY fica fora do MVP (decisão Q-IR-5). Relatos de usuários chegam por canais oficiais externos e são registrados por `INCIDENT_RESPONDER`.

### 3.1 Severidade (definição final)
| Nível | Critério | Exemplos | Ações obrigatórias adicionais |
|---|---|---|---|
| `SEV1` | Raiz de confiança comprometida ou suspeita fundamentada | Chave de assinatura ou de auditoria comprometida; publicação não autorizada; rollback confirmado | Revogação de chave e recuperação por nova época (`key-management.md` §10); checkpoint de auditoria imediato |
| `SEV2` | Canal ou conta da VERITY comprometidos, com impacto possível em usuários | Canal registrado sob controle de terceiros; sessão administrativa comprometida | Revogação da entrada ou das sessões; revisão da auditoria do período |
| `SEV3` | Suspeita sem impacto confirmado | Canal falso imitando um canal registrado (não há o que revogar; o canal falso não está no registro); achado `SELF` sem exploração | Comunicação preventiva quando aplicável; acompanhamento |

Mudança de severidade gera `IncidentEscalated` e entrada na timeline.

### 3.2 Cenários e ações aplicáveis
| Cenário | Severidade típica | Revogação | Observação |
|---|---|---|---|
| Canal falso imitando canal registrado | `SEV3` ou `SEV2` | Não (o canal falso não consta do registro) | Comunicação por canal independente; `NOT_RECOGNIZED` já protege quem verifica |
| Canal registrado comprometido | `SEV2` | Revogar a entrada (UC-TR-04) | Verificação pós-revogação obrigatória |
| Chave de assinatura comprometida | `SEV1` | Revogar a chave (UC-TR-06) e recuperar por nova época | Depende de cerimônia no Offline Signer |
| Sessão ou conta administrativa comprometida | `SEV2` | Revogar sessões; revogar publicações feitas pela conta, se houver | Revisar auditoria do período |
| Rollback detectado | `SEV1` até descartado | Conforme a causa | Preservar o documento apresentado como evidência |
| Achado de segurança relevante | Conforme impacto | Conforme o caso | Correlação com Security Assurance (UC-IR-11) |

## 4. Papéis e responsabilidades
Papéis do incidente (`RoleAssignment`) são diferentes dos papéis do sistema (RBAC). Cada papel do incidente exige um papel do sistema.

| Papel no incidente | Papel do sistema exigido | Quando deve estar atribuído | Responsabilidades |
|---|---|---|---|
| Comandante (IC) | `INCIDENT_COMMANDER` | Até o fim de P0 | Decide, prioriza, aprova comunicações, pede revogação, encerra |
| Escriba | `INCIDENT_RESPONDER` | Até o fim de P0 | Mantém a timeline completa e as decisões |
| Líder técnico | `INCIDENT_RESPONDER` | Até o fim de P1 | Escopo, contenção, evidências técnicas, acompanha revogação |
| Líder de comunicação | `INCIDENT_RESPONDER` | Até o fim de P1 | Prepara comunicações por canal independente |
| Executor da revogação (Trust) | `PUBLISHER` ou `KEY_CUSTODIAN` | Quando a revogação é pedida | Executa a revogação e a publicação com o Offline Signer |
| Custodiante de auditoria | `AUDIT_CUSTODIAN` (decisão Q-SEC-5, Lote 7) | No encerramento | Assina o checkpoint de encerramento |
| Revisor da revogação emergencial | `PUBLISHER` ou `KEY_CUSTODIAN`, pessoa diferente do executor | Antes do encerramento | Revisão posterior obrigatória (ADR-0014) |

RACI por fase (R executa, A responde pelo resultado, C consultado, I informado):

| Fase | IC | Escriba | Líder técnico | Líder de comunicação | Executor Trust | Custodiante de auditoria |
|---|---|---|---|---|---|---|
| P0 declarar e preservar | A | R | R | I | I | — |
| P1 escopo e severidade | A | R | R | C | C | — |
| P2 contenção e revogação | A | R | R | I | R | — |
| P3 comunicação e recuperação | A | R | C | R | I | — |
| Encerramento | A, R | R | C | C | C | R (checkpoint) |

### 4.1 Equipe mínima e acúmulo de funções (decisão Q-IR-6)
- O exercício do playbook exige **no mínimo três pessoas distintas** com papéis atribuídos (critério CL-09).
- Decisão Q-IR-7 (Lote 9): o mínimo depende do cenário e decorre das regras de segregação, sem exceção para equipes pequenas: **três** pessoas no caso geral; **quatro** quando houver `RISK_ACCEPTED` ou comprometimento de chave; **cinco** no comprometimento de chave quando a própria pessoa que executou a revogação (B) estiver sob suspeita, porque a alteração de confiança da nova chave exige aprovação dupla por outro `KEY_CUSTODIAN` (ADR-0014).
- Uma pessoa pode acumular papéis do incidente somente quando o acúmulo não viola nenhuma regra de segregação abaixo. A atribuição que violaria uma regra é rejeitada (`SOD_CONFLICT`).
- O comandante acumular escriba é permitido, mas gera aviso no painel (carga de trabalho, não segregação).

| ID | Regra de segregação | Origem |
|---|---|---|
| SoD-IR-01 | Quem confirma `FALSE_ALARM` não é o comandante nem quem declarou o incidente | Q-IR-3 |
| SoD-IR-02 | Quem aprova `RISK_ACCEPTED` não é o comandante que propôs nem quem executou a revogação em Trust | Q-IR-2 |
| SoD-IR-03 | Quem revisa a revogação emergencial não é quem a executou | ADR-0014, SoD-02 |
| SoD-IR-04 | Quem assina o checkpoint de encerramento não é o custodiante da chave do registro | SoD-05 |
| SoD-IR-05 | Quem assina o checkpoint de encerramento não tomou decisão de encerramento ou de exceção no incidente: não é o comandante, nem o aprovador de `RISK_ACCEPTED`, nem o confirmador de `FALSE_ALARM` | Q-IR-7 (Lote 9) |

Exemplo de distribuição válida com três pessoas (Lote 6; **substituído** pela tabela "Distribuições válidas" abaixo nos casos em que C acumulava aprovação de `RISK_ACCEPTED` ou confirmação de `FALSE_ALARM` com a assinatura do checkpoint, combinação proibida por SoD-IR-05):

| Pessoa | Papéis do incidente | Papéis do sistema exigidos |
|---|---|---|
| A | Comandante e líder de comunicação | `INCIDENT_COMMANDER` |
| B | Líder técnico, escriba e executor da revogação em Trust | `INCIDENT_RESPONDER`, `PUBLISHER` ou `KEY_CUSTODIAN` |
| C | Revisor da revogação emergencial de entrada, aprovador de `RISK_ACCEPTED` de entrada ou confirmador de `FALSE_ALARM`, custodiante de auditoria | `PUBLISHER`, `INCIDENT_COMMANDER` (para confirmar falso alarme), `AUDIT_CUSTODIAN` |

Se B também for o custodiante da chave do registro, C precisa ser o custodiante de auditoria (SoD-IR-04).

Ajuste do Lote 7 (SoD-07): `AUDIT_CUSTODIAN` não acumula `KEY_CUSTODIAN` nem `ADMIN`. Por isso C não pode revisar revogação de chave. Num incidente de chave comprometida com três pessoas, a revisão da revogação de chave e a aprovação de `RISK_ACCEPTED` de chave cabem a A, se A tiver `KEY_CUSTODIAN` e não tiver executado a revogação; a aprovação de `RISK_ACCEPTED` não pode ser do comandante (SoD-IR-02), então nesse cenário exige uma quarta pessoa ou outro comandante. Isso fica registrado como limitação da equipe mínima.

#### Distribuições válidas (decisão Q-IR-7, Lote 9)
Conferidas contra SoD-07 e SoD-IR-01 a SoD-IR-05. Papéis do sistema entre parênteses.

| Cenário | A | B | C | D |
|---|---|---|---|---|
| Canal, revogação verificada (3) | Comandante, comunicação (`INCIDENT_COMMANDER`, `INCIDENT_RESPONDER`) | Declarante, técnico, escriba, executor, assinante da publicação (`INCIDENT_RESPONDER`, `PUBLISHER`, `KEY_CUSTODIAN`) | Revisor emergencial, assinante do checkpoint (`PUBLISHER`, `AUDIT_CUSTODIAN`) | — |
| Canal com `RISK_ACCEPTED` (4) | Comandante, propõe o risco, comunicação | Técnico, escriba, executor, assinante da publicação (`PUBLISHER`, `KEY_CUSTODIAN`) | Revisor emergencial, aprovador do risco (`PUBLISHER`) | Assinante do checkpoint (`AUDIT_CUSTODIAN`, opcionalmente `AUDITOR`) |
| Chave comprometida, SEV1 (4) | Comandante, comunicação | Técnico, escriba, executor da revogação da chave; aprova a alteração de confiança da nova chave preparada por C (`KEY_CUSTODIAN`) | Revisor emergencial, aprovador do risco se houver, gera a nova chave em estação limpa, assina a publicação na nova época (`KEY_CUSTODIAN`) | Assinante do checkpoint (`AUDIT_CUSTODIAN`, `AUDITOR`) |
| Chave comprometida com B sob suspeita (5) | Como acima | Afastado das aprovações | Como acima | Como acima; a quinta pessoa é um `KEY_CUSTODIAN` que aprova a alteração de confiança preparada por C |
| Falso alarme (3) | Comandante | Declarante, assinante do checkpoint (`INCIDENT_RESPONDER`, `AUDIT_CUSTODIAN`) | Confirmador do falso alarme (`INCIDENT_COMMANDER`) | — |

#### Indisponibilidade de custodiante (decisão Q-IR-7)
- Papéis sem chave (comandante, revisor, aprovador, confirmador) têm suplente designado antes do exercício, com os mesmos papéis do sistema e sujeito às mesmas regras.
- Papéis com chave (`KEY_CUSTODIAN`, `AUDIT_CUSTODIAN`): **não há procedimento de emergência ("break-glass") no MVP**. A ação dependente espera: a revogação fica pendente e o incidente não encerra; o checkpoint fica em `CHECKPOINT_PENDING` e o incidente permanece `RECOVERING`.
- A exposição é limitada pela validade máxima do registro (P-TR-01, 24 h) mais o cache (P-TR-02): sem nova assinatura, o registro expira e as verificações passam a `UNABLE_TO_CONFIRM`. Isso é perda de disponibilidade, não de integridade, e fica registrado como risco residual.
- A cópia de recuperação da chave (`docs/security/key-management.md` §2) serve só para perda da chave, com procedimento próprio, fora do fluxo rápido do incidente.
- Uma chave ativa por custodiante, que eliminaria o ponto único sem break-glass, é evolução que exige ADR.

## 5. Playbook de 30 minutos (objetivo operacional)
Catálogo de ações em `docs/domain/incident-response.md` §6. Este design acrescenta a classificação crítica e a evidência gerada:

| Fase | Ação | Crítica | Evidência gerada |
|---|---|---|---|
| P0 | Declarar incidente | Sim | `IncidentDeclared`, entrada na timeline |
| P0 | Designar comandante e escriba | Sim | `RoleAssignment` |
| P0 | Abrir canal interno seguro | Não | Entrada na timeline |
| P0 | Preservar evidências iniciais | Sim | `EvidenceRef` com hash e entrada de custódia `COLLECTED` |
| P1 | Validar escopo e identificadores afetados | Sim | Lista de alvos na timeline |
| P1 | Classificar severidade final | Sim | Status `TRIAGED` |
| P1 | Congelar alterações não essenciais | Não | Entrada na timeline |
| P2 | Pedir revogação (quando o cenário exige) | Sim | `RevocationRequested`, rastreamento da revogação |
| P2 | Confirmar e verificar a revogação | Sim | Evento de Trust e resultado da verificação pós-revogação (§6) |
| P2 | Notificar responsáveis internos | Não | `CommunicationRecorded` |
| P3 | Orientar usuários por canal independente | Sim quando houver usuários afetados | `CommunicationRecorded` aprovado |
| P3 | Acompanhar impacto e registrar decisões | Não | Entradas de decisão |
| P3 | Planejar recuperação | Sim | Plano na timeline; status `RECOVERING` |

### 5.1 Medição de tempo
- `declared_at` é o instante zero. Cada ação registra início, conclusão e atraso em relação ao tempo-alvo.
- Métricas do incidente: sinal até declaração, declaração até `CONTAINED`, pedido até revogação verificada, declaração até a primeira orientação aos usuários, duração total.
- O resumo de encerramento mostra meta versus tempo registrado. Atraso é exibido, nunca ocultado (I-IR-10).
- Só exercícios com dados sintéticos, executados e registrados, podem ser citados como resultado. Até lá, o texto é "meta de 30 minutos, não demonstrada".

### 5.2 Dependência crítica do tempo
A revogação exige nova publicação assinada no Offline Signer (ADR-0013). Mesmo com aprovação única na via emergencial (ADR-0014), a etapa P2 depende da disponibilidade do custodiante. Essa dependência é o principal risco para a meta de 30 minutos (§14).

## 6. Revogação verificável
Estados do rastreamento de revogação (`RevocationTracking`) dentro da ação:

`RECOMMENDED → REQUESTED → ACCEPTED_BY_TRUST → CONFIRMED → VERIFIED`, com `FAILED` (nova tentativa idempotente), `CANCELLED` (somente antes de `ACCEPTED_BY_TRUST`) e o estado excepcional `RISK_ACCEPTED` (§6.1), alcançável somente a partir de `ACCEPTED_BY_TRUST`, `CONFIRMED` ou `FAILED` depois do aceite.

| Estado | Significado | Evidência exigida |
|---|---|---|
| `REQUESTED` | Pedido enviado com chave de idempotência | Registro do pedido |
| `ACCEPTED_BY_TRUST` | Trust aceitou e criou o pedido de publicação emergencial | Identificador do pedido em Trust |
| `CONFIRMED` | Evento `ChannelRevoked` ou `SigningKeyRevoked` recebido pela outbox (ADR-0015) | `event_id`, `previous_sequence`, `new_sequence` |
| `VERIFIED` | Verificação independente confirma o efeito | Resultado da verificação abaixo |
| `RISK_ACCEPTED` | Exceção: verificação não pôde ser concluída e o risco foi aceito formalmente. **Não** significa revogação confirmada | Todos os itens do §6.1 |

Verificação pós-revogação (UC-IR-14), executada por Incident Response chamando as interfaces públicas de Trust, não o banco:
- **Entrada revogada:** `VerifyIdentifier` sobre o identificador revogado retorna `NOT_RECOGNIZED` com `CHANNEL_REVOKED` e `registry_version` com `sequence ≥ new_sequence`.
- **Chave revogada:** as âncoras públicas mostram a chave como revogada e um documento assinado por ela é rejeitado com `KEY_REVOKED`.
- Tentativas conforme P-IR-03. Sem sucesso no prazo: ação `FAILED` com motivo `REVOCATION_NOT_VERIFIED` e sugestão de escalonamento.
- A reconciliação por `RevocationCommands.status` continua disponível quando o evento não chega.

Regras:
- A ação só fica `DONE` em `VERIFIED` (I-IR-13).
- Depois de `ACCEPTED_BY_TRUST`, a revogação não pode ser cancelada nem marcada `SKIPPED`; só termina em `VERIFIED` ou, excepcionalmente, em `RISK_ACCEPTED` (§6.1); caso contrário permanece pendente (I-IR-14).
- O incidente não encerra com revogação em `REQUESTED`, `ACCEPTED_BY_TRUST`, `CONFIRMED` ou `FAILED` (I-IR-07, FR-IR-08).

### 6.1 Aceitação excepcional de risco: `RISK_ACCEPTED` (decisão Q-IR-2)
Uso: revogação aceita por Trust cuja verificação pós-revogação não pode ser concluída (por exemplo, falha persistente da verificação depois de esgotado P-IR-03 e das tentativas de reconciliação).

`RISK_ACCEPTED` **não é revogação confirmada**. Ele registra que a organização decidiu prosseguir sem a comprovação, com responsável e plano. Ele nunca é exibido, contado ou exportado como `VERIFIED`, e o incidente que o contém nunca é encerrado como `RESOLVED`.

| Exigência | Regra |
|---|---|
| Autoridade explícita | Proposta pelo comandante; aprovada por outra pessoa com o papel de Trust correspondente (`PUBLISHER` para entrada, `KEY_CUSTODIAN` para chave), que não seja o comandante nem o executor da revogação (SoD-IR-02); ambos com reautenticação recente (P-SEC-03) |
| Justificativa | Texto obrigatório explicando por que a verificação não pode ser concluída |
| Evidências | Referências às tentativas de verificação e reconciliação, com resultados (`EvidenceRef` com hash) |
| Responsável | Pessoa dona do risco residual, identificada |
| Risco residual | Descrição do que pode continuar acontecendo (por exemplo, o identificador ainda aparecer como reconhecido para algum verificador) |
| Plano de acompanhamento | Ações, responsável e prazo, incluindo novas tentativas de verificação |
| Auditoria | Proposta, aprovação e conteúdo registrados na auditoria encadeada |

Regras de apresentação:
- No painel e nos relatórios, `RISK_ACCEPTED` aparece com rótulo próprio ("risco aceito, revogação não verificada") e aviso visual distinto de `VERIFIED`.
- A ação correspondente nunca recebe `DONE`: seu status passa a `RISK_ACCEPTED` e ela é contada separadamente das ações concluídas.
- Se a verificação for obtida depois, registra-se nota pós-incidente "verificada posteriormente" com a evidência; o resultado do encerramento não muda retroativamente.
- A verificação comprova o estado no backend da VERITY. Verificadores externos só refletem a revogação depois de atualizar o cache (até P-TR-02 se estiverem conectados); isso é informado na comunicação aos usuários.

## 7. Evidências e cadeia de custódia
### 7.1 Preservação
- Coleta com SHA-256 calculado no momento da coleta; o artefato vai para o evidence store, endereçado por hash, em espaço próprio de Incident Response.
- Campos: tipo, hash, local, coletado por, horário, método ou origem, descrição, classificação (`data-model.md` §6), marcação de sanitização.
- Coleta mínima (FR-IR-06): dados pessoais de terceiros em capturas são removidos antes do armazenamento; quando o original for indispensável, a evidência é classificada como Confidencial e o acesso fica restrito a comandante e `AUDITOR`. Na demo, só dados sintéticos.
- Arquivos seguem P-IR-05 e as regras de arquivo de `specs/security-lab/design.md` Parte D.

### 7.2 Cadeia de custódia
Cada evidência tem um registro de custódia somente acrescentável:

| Tipo de entrada | Quando | Dados |
|---|---|---|
| `COLLECTED` | Coleta | Quem, quando, como, hash |
| `STORED` | Gravação no evidence store | Local, hash conferido |
| `ACCESSED` | Toda leitura do artefato | Quem, quando, finalidade |
| `EXPORTED` | Exportação em pacote | Quem, quando, destino, hash do pacote |
| `TRANSFERRED` | Passagem de responsabilidade | De quem, para quem, quando |
| `VERIFIED` | Reconferência de hash | Quem, quando, resultado |

- Toda entrada de custódia também entra na auditoria encadeada (ADR-0012).
- O hash é reconferido em todo acesso, exportação e no encerramento. Divergência gera `INTEGRITY_MISMATCH`, bloqueia o encerramento e abre sinal `SEV1` (T-45).

### 7.3 Sobrevivência ao incidente
- Evidências e timeline não são apagadas no encerramento; a retenção segue P-IR-06.
- O resumo de encerramento inclui o manifesto de evidências (lista de hashes) e entra na auditoria.
- O encerramento exige checkpoint de auditoria assinado (P-SEC-15), o que ancora o manifesto na cadeia assinada.
- Pacote de exportação: manifesto, artefatos, registro de custódia, trecho da auditoria e instruções do comando de verificação.

## 8. Comunicação
| Tipo | Público | Canal | Aprovação | Regras |
|---|---|---|---|---|
| Notificação interna | Equipe e responsáveis | Canal interno seguro | Comandante | Sem segredos nem tokens |
| Orientação a usuários | Usuários potencialmente afetados | Canal independente, obtido fora da mensagem suspeita | Comandante | Nunca pedir credenciais, códigos ou assinaturas; não chamar `NOT_RECOGNIZED` de fraude; informar o tempo de atualização de verificadores externos |

- Status: `DRAFT → APPROVED → RECORDED_AS_SENT`. No MVP, `NotificationPort` só registra; nada é enviado de fato.
- Textos vêm de modelos revisados em pt-BR, en e es (ADR-0007).

## 9. Escalonamento
Gatilhos que geram sugestão (a decisão é do comandante e fica na timeline):
- ação crítica com atraso acima de P-IR-02;
- revogação `FAILED` ou não verificada no prazo de P-IR-03;
- nova evidência que aumenta o impacto;
- suspeita de comprometimento de chave (passa a `SEV1`);
- sinal correlato de Security Assurance.

## 10. Encerramento
Critérios verificados por `ClosurePolicy`. Todos são obrigatórios para `RESOLVED`:

| ID | Critério | Motivo de bloqueio |
|---|---|---|
| CL-01 | Comandante e escriba atribuídos durante todo o incidente | `ROLE_MISSING` |
| CL-02 | Ações críticas `DONE`, ou `SKIPPED` com justificativa quando permitido | `CRITICAL_ACTION_PENDING` |
| CL-03 | Toda revogação pedida em `VERIFIED` (para `RESOLVED`) ou em `VERIFIED`/`RISK_ACCEPTED` com aceitação completa (para `CLOSED_WITH_ACCEPTED_RISK`) | `REVOCATION_UNCONFIRMED`, `REVOCATION_UNVERIFIED` ou `RISK_ACCEPTANCE_INCOMPLETE` |
| CL-04 | Toda revogação emergencial com revisão posterior concluída | `EMERGENCY_REVIEW_PENDING` |
| CL-05 | Comunicações obrigatórias registradas | `COMMUNICATION_MISSING` |
| CL-06 | Hashes de todas as evidências reconferidos | `EVIDENCE_UNVERIFIED` |
| CL-07 | Resumo de encerramento com métricas, decisões, risco residual e pendências | `SUMMARY_MISSING` |
| CL-08 | Checkpoint de auditoria assinado após o resumo | `CHECKPOINT_PENDING` |
| CL-09 | Pessoas distintas com papéis atribuídos no mínimo do cenário (3 geral; 4 com `RISK_ACCEPTED` ou chave comprometida; 5 com o executor sob suspeita, §4.1) e nenhuma violação de SoD-IR-01 a SoD-IR-05 | `TEAM_MINIMUM_NOT_MET` ou `SOD_CONFLICT` |

### 10.1 Resultados de encerramento
| Resultado | Quando | Critérios |
|---|---|---|
| `RESOLVED` | Encerramento normal | CL-01 a CL-09, todas as revogações em `VERIFIED` |
| `CLOSED_WITH_ACCEPTED_RISK` | Ao menos uma revogação em `RISK_ACCEPTED` | CL-01 a CL-09 com a variante de CL-03; resumo lista cada aceitação de risco, responsável, risco residual e plano; o plano continua acompanhado em notas pós-incidente |
| `FALSE_ALARM` | A partir de `DECLARED` ou `TRIAGED`, sem revogação pedida | Justificativa, confirmação por segunda pessoa independente (SoD-IR-01, decisão Q-IR-3) com reautenticação recente, CL-06 a CL-09 |

`CLOSED_WITH_ACCEPTED_RISK` é um encerramento excepcional e nunca é somado a `RESOLVED` em métricas ou relatórios.

Depois do encerramento: só notas pós-incidente (I-IR-08); revisão pós-incidente agendada dentro de P-IR-04 (UC-IR-16), com lições e ações de melhoria registradas.

## 11. API (esboço; contrato completo no Lote 8)
| Método e rota | Caso de uso | Papel |
|---|---|---|
| `POST /api/v1/admin/incidents/signals` | UC-IR-12 | `INCIDENT_RESPONDER` |
| `POST /api/v1/admin/incidents/signals/{id}/triage` | UC-IR-13 | `INCIDENT_RESPONDER` ou `INCIDENT_COMMANDER` |
| `POST /api/v1/admin/incidents` | UC-IR-01 | `INCIDENT_RESPONDER` |
| `POST /api/v1/admin/incidents/{id}/roles` | UC-IR-02 | `INCIDENT_COMMANDER` |
| `POST /api/v1/admin/incidents/{id}/actions/{action_id}` | UC-IR-04 | Responsável pela ação |
| `POST /api/v1/admin/incidents/{id}/revocations` | UC-IR-05 | `INCIDENT_COMMANDER` (e papel exigido em Trust) |
| `POST /api/v1/admin/incidents/{id}/revocations/{rid}/verify` | UC-IR-14 | Sistema ou líder técnico |
| `POST /api/v1/admin/incidents/{id}/evidence` | UC-IR-06 | `INCIDENT_RESPONDER` |
| `POST /api/v1/admin/incidents/{id}/evidence/export` | UC-IR-15 | `INCIDENT_COMMANDER` ou `AUDITOR`, com step-up |
| `POST /api/v1/admin/incidents/{id}/communications` | UC-IR-07 | `INCIDENT_RESPONDER`, aprovação do comandante |
| `POST /api/v1/admin/incidents/{id}/close` | UC-IR-09 | `INCIDENT_COMMANDER`, com step-up |
| `POST /api/v1/admin/incidents/{id}/revocations/{rid}/risk-acceptance` | UC-IR-17 (proposta) | `INCIDENT_COMMANDER`, com step-up |
| `POST /api/v1/admin/incidents/{id}/revocations/{rid}/risk-acceptance/approve` | UC-IR-17 (aprovação) | `PUBLISHER` ou `KEY_CUSTODIAN` independente (SoD-IR-02), com step-up |
| `POST /api/v1/admin/incidents/{id}/false-alarm/confirm` | UC-IR-18 | `INCIDENT_COMMANDER` independente (SoD-IR-01), com step-up |
| `GET /api/v1/admin/incidents/{id}` | UC-IR-10 | `INCIDENT_RESPONDER`, `INCIDENT_COMMANDER`, `AUDITOR` |

Todas as rotas exigem sessão administrativa, CSRF e autorização no caso de uso (`specs/security-lab/design.md` Partes B e C).

## 12. Tratamento de falhas
| Situação | Resultado |
|---|---|
| Sinal sem triagem no prazo | Destaque no painel e sugestão de escalonamento |
| Trust indisponível no pedido de revogação | `FAILED`, nova tentativa idempotente |
| Evento de confirmação não chega | Reconciliação por `RevocationCommands.status`; ação permanece pendente |
| Verificação pós-revogação falha no prazo | `REVOCATION_NOT_VERIFIED`, escalonamento sugerido, encerramento bloqueado |
| Hash de evidência divergente | `INTEGRITY_MISMATCH`, encerramento bloqueado, sinal `SEV1` |
| Evidence store indisponível | Entrada na timeline de que a evidência não foi preservada, com motivo; nova tentativa |
| Custodiante de auditoria indisponível no encerramento | `CHECKPOINT_PENDING`; incidente permanece `RECOVERING` |
| Tentativa de editar timeline ou custódia | Rejeição; somente nova entrada de correção |
| Aceitação de risco sem justificativa, evidência, responsável, risco residual ou plano | `RISK_ACCEPTANCE_INCOMPLETE` |
| Aprovação de risco ou confirmação de falso alarme pela pessoa impedida | `SOD_CONFLICT` |
| Atribuição de papel que viola segregação | `SOD_CONFLICT` |
| Encerramento com menos de três pessoas | `TEAM_MINIMUM_NOT_MET` |
| Encerramento abaixo do mínimo do cenário (4 com `RISK_ACCEPTED` ou chave; 5 com executor sob suspeita) | `TEAM_MINIMUM_NOT_MET` |
| Assinante do checkpoint é comandante, aprovador de risco ou confirmador de falso alarme | `SOD_CONFLICT` (SoD-IR-05) |

## 13. Testes planejados
| Grupo | Casos | Critérios |
|---|---|---|
| Sinais | Registro, dono, triagem vencida, `DISMISSED` sem justificativa rejeitado | AC-IR-09 |
| Papéis | Encerramento sem comandante ou escriba bloqueado; papel do incidente sem papel do sistema rejeitado | AC-IR-01, AC-IR-15 |
| Revogação | Cada transição do rastreamento; `DONE` só em `VERIFIED`; cancelamento após aceite rejeitado | AC-IR-04, AC-IR-10 |
| Verificação pós-revogação | Entrada revogada retorna `CHANNEL_REVOKED`; chave revogada retorna `KEY_REVOKED`; prazo esgotado | AC-IR-10 |
| Encerramento | Cada motivo CL-01 a CL-08 bloqueia; todos satisfeitos permitem `RESOLVED` | AC-IR-08, AC-IR-11, AC-IR-15 |
| Custódia | Toda leitura gera `ACCESSED`; hash divergente bloqueia | AC-IR-12, AC-IR-13 |
| Tempo | Métricas calculadas com relógio injetado; atraso exibido | AC-IR-14 |
| Exercício | Roteiro sintético completo, cronometrado e registrado como evidência | AC-IR-14 (somente após execução) |
| Autorização | Matriz rota × papel × sem sessão, pela API | AC-IR-01 |
| Aceitação de risco | Cada campo obrigatório ausente; aprovador impedido; transição a partir de estado não permitido; painel e exportação nunca mostram `VERIFIED` nem `RESOLVED` | AC-IR-16, AC-IR-17 |
| Falso alarme | Confirmação pelo comandante ou por quem declarou rejeitada; confirmação independente aceita | AC-IR-18 |
| Equipe e segregação | Encerramento com duas pessoas bloqueado; atribuição em conflito rejeitada; distribuição do §4.1 aceita | AC-IR-19 |

## 14. Riscos residuais
- A meta de 30 minutos depende da disponibilidade do custodiante para a cerimônia no Offline Signer.
- Verificadores externos podem demorar até P-TR-02 para refletir a revogação; quem não atualiza continua vendo a versão anterior até o cache expirar.
- Equipe pequena reduz a separação real entre papéis do incidente.
- Sem envio real de comunicações no MVP; a orientação a usuários é simulada.
- O encerramento depende do custodiante de auditoria para o checkpoint.
- `CLOSED_WITH_ACCEPTED_RISK` deixa um risco conhecido em aberto; o controle depende do cumprimento do plano de acompanhamento.
- Com três pessoas, a mesma pessoa tende a concentrar vários papéis de revisão (pessoa C no §4.1), reduzindo a independência prática.

## 15. Questões abertas
Decididas em 2026-11-28 (detalhes em `docs/architecture/decision-register.md`):
- **Q-IR-2 (decidida):** estado excepcional `RISK_ACCEPTED` com autoridade explícita, justificativa, evidências, responsável, risco residual e plano (§6.1); resultado `CLOSED_WITH_ACCEPTED_RISK` (§10.1).
- **Q-IR-3 (decidida):** `FALSE_ALARM` exige confirmação por segunda pessoa independente (SoD-IR-01).
- **Q-IR-4 (decidida):** P-IR-01 a P-IR-06 aprovados como valores iniciais, sujeitos a validação em exercícios.
- **Q-IR-5 (decidida):** canal público de relatos fora do MVP.
- **Q-IR-6 (decidida):** mínimo de três pessoas; acúmulo de funções só sem conflito de segregação (§4.1, CL-09).

Nenhuma questão nova aberta neste documento até o fechamento do Lote 6.

Aberta no Lote 7:
- **Q-IR-7 (decidida no Lote 9):** SoD-IR-05; equipe mínima por cenário (3, 4 ou 5); sem break-glass no MVP; `CHECKPOINT_PENDING` quando o custodiante estiver indisponível; regras de segregação existentes preservadas (§4.1, CL-09).
