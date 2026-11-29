# Domínio — Incident Response

- Status: **planned**. Nenhum elemento deste documento está implementado.
- Referências: `docs/architecture/blueprint.md` §8, `specs/incident-response/requirements.md` (FR-IR-01 a FR-IR-11), `docs/security/key-management.md` (seção Incidentes), ADR-0012, ADR-0014, ADR-0015, `docs/architecture/context-map.md`.
- Sinais, severidade, papéis, revogação verificável, cadeia de custódia, encerramento e parâmetros P-IR: `specs/incident-response/design.md`.
- Atualizado em 2026-11-28 (Lote 6): sinal com dono, rastreamento de revogação até `VERIFIED`, cadeia de custódia, invariantes I-IR-12 a I-IR-17, casos de uso UC-IR-12 a UC-IR-16 e critérios AC-IR-09 a AC-IR-15.
- Fechamento do Lote 6 (2026-11-28, decisões Q-IR-2 a Q-IR-6): estado excepcional `RISK_ACCEPTED`, resultados de encerramento, confirmação independente de falso alarme, equipe mínima de três pessoas; I-IR-18 a I-IR-20, UC-IR-17 e UC-IR-18, AC-IR-16 a AC-IR-19.

## 1. Objetivo e limites
**Objetivo:** conduzir uma resposta simulada a incidente com playbook de 30 minutos, papéis definidos, timeline auditável, preservação de evidências e encerramento formal.

**Dentro do contexto:** declaração, triagem, atribuição de papéis, ações do playbook, pedidos de revogação, registro de comunicações, escalonamento, preservação de evidências e encerramento.

**Fora do contexto:** revogar diretamente canais ou chaves (Trust & Identity faz isso), enviar notificações reais no MVP, investigar sistemas externos e prometer tempo de resposta operacional real. O playbook é um roteiro de exercício (blueprint §8).

## 2. Linguagem ubíqua
| Termo | Significado |
|---|---|
| Incidente | Evento declarado que ameaça canais, chaves, sessões ou usuários da VERITY. |
| Severidade | `SEV1` (raiz de confiança comprometida: chave, publicação não autorizada, rollback confirmado), `SEV2` (canal registrado ou conta administrativa comprometidos), `SEV3` (suspeita sem impacto confirmado, incluindo canal falso que não consta do registro). Definição final em `specs/incident-response/design.md` §3.1. |
| Sinal | Alerta ou relato recebido; tem dono e precisa de decisão (`DECLARED`, `DISMISSED`, `MERGED`). Não é incidente até ser declarado. |
| Revogação verificada | Revogação confirmada por evento de Trust e comprovada por verificação independente do resultado. |
| Cadeia de custódia | Registro somente acrescentável de coleta, armazenamento, acesso, exportação, transferência e reconferência de cada evidência. |
| Manifesto de evidências | Lista de hashes das evidências do incidente, incluída no resumo de encerramento. |
| Origem | `USER_REPORT`, `OPERATOR`, `SECURITY_FINDING`, `ROLLBACK_SIGNAL`. |
| Comandante (IC) | Pessoa que decide e coordena; uma por vez. |
| Líder técnico | Executa contenção e pede revogações. |
| Líder de comunicação | Prepara e registra comunicações. |
| Escriba | Mantém a timeline. |
| Fase | `P0` (0–5 min), `P1` (5–10), `P2` (10–20), `P3` (20–30). |
| Ação | Item do playbook com responsável, tempo-alvo e critério de conclusão. |
| Status da ação | `RECOMMENDED`, `PENDING`, `IN_PROGRESS`, `DONE`, `SKIPPED` (com justificativa), `FAILED`, e `RISK_ACCEPTED` (exclusivo de revogação não verificada; não equivale a `DONE`). |
| Aceitação de risco (`RISK_ACCEPTED`) | Decisão formal e excepcional de prosseguir com uma revogação aceita por Trust que não pôde ser verificada. Não é revogação confirmada. |
| Resultado de encerramento | `RESOLVED` (normal), `CLOSED_WITH_ACCEPTED_RISK` (excepcional, com risco aceito) ou `FALSE_ALARM` (confirmado por segunda pessoa independente). |
| Timeline | Sequência append-only de registros do incidente. |
| Evidência preservada | Referência a artefato com hash, origem e horário. |
| Canal independente | Meio de contato obtido fora da mensagem suspeita, usado na orientação aos usuários. |
| Escalonamento | Aumento de severidade ou envolvimento de nível superior. |
| Encerramento | Conclusão formal com resumo, pendências e lições. |

## 3. Entidades e Value Objects
**Entidades (dentro do agregado `Incident`)**
- `TimelineEntry`: `sequence`, `occurred_at`, `actor`, `kind`, `summary`, `refs`. Correções são novas entradas que apontam para a corrigida.
- `IncidentAction`: `action_id`, fase, descrição, papel responsável, `target_minute`, `status`, `result`, `external_ref` (por exemplo, nova sequência do registro).
- `RoleAssignment`: papel, pessoa, início e fim.
- `CommunicationRecord`: público-alvo, canal, template, status (`DRAFT`, `APPROVED`, `RECORDED_AS_SENT`), aprovador.
- `CustodyEntry`: evidência, tipo (`COLLECTED`, `STORED`, `ACCESSED`, `EXPORTED`, `TRANSFERRED`, `VERIFIED`), ator, horário, finalidade, hash conferido.

**Entidade raiz separada**
- `IncidentSignal`: origem, dono, estado (`RECEIVED`, `ASSIGNED`, `TRIAGED`), decisão (`DECLARED`, `DISMISSED`, `MERGED`), justificativa, `incident_id` quando declarado ou anexado.

**Value Objects**
- `IncidentId`, `Severity`, `IncidentSource`, `IncidentStatus`, `PlaybookPhase`, `ActionStatus`, `TargetTime`, `EvidenceRef` (hash, localização, tipo, horário), `ClosureSummary`.
- `RevocationTracking` (`REQUESTED`, `ACCEPTED_BY_TRUST`, `CONFIRMED`, `VERIFIED`, `FAILED`, `CANCELLED`, `RISK_ACCEPTED`; pedido em Trust, `event_id`, `previous_sequence`, `new_sequence`, resultado da verificação pós-revogação).
- `RiskAcceptance` (quem propôs, quem aprovou, justificativa, evidências, responsável pelo risco, risco residual, plano de acompanhamento com prazo, horários).
- `ClosureOutcome` (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK`, `FALSE_ALARM`) e `FalseAlarmConfirmation` (quem confirmou, horário).
- `ClosureCriteriaResult` (CL-01 a CL-08 e motivos de bloqueio), `ActionTiming` (início, conclusão, meta, atraso).

## 4. Agregados e Aggregate Roots
| Agregado | Root | Conteúdo | Fronteira de consistência |
|---|---|---|---|
| Incidente | `Incident` | Timeline, ações, papéis, comunicações, evidências | Transições de status, append-only, regras de encerramento |
| Playbook | `PlaybookTemplate` | Fases e ações padrão, versionadas | Versão usada por um incidente não muda depois |
| Sinal | `IncidentSignal` | Origem, dono, decisão | Todo sinal termina com decisão justificada |

Ciclo de vida: `DECLARED → TRIAGED → CONTAINED → RECOVERING → CLOSED`. `DECLARED` ou `TRIAGED` podem ir a `CLOSED` como `FALSE_ALARM`, com justificativa.

Atualização do fechamento do Lote 6: `CLOSED` tem resultado `RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK` ou `FALSE_ALARM`; `FALSE_ALARM` também exige confirmação por segunda pessoa independente (I-IR-19).

## 5. Invariantes de negócio
- **I-IR-01:** incidente nasce com severidade, origem, autor e horário (FR-IR-01).
- **I-IR-02:** há exatamente um comandante ativo depois de `P0`; a troca é registrada na timeline.
- **I-IR-03:** a timeline é append-only; nada é editado ou removido (FR-IR-02, ADR-0012).
- **I-IR-04:** ação que depende de outro contexto (revogação) só fica `DONE` depois do evento de confirmação desse contexto. Pedido enviado é `IN_PROGRESS`.
- **I-IR-05:** pedido de revogação exige papel autorizado, incidente não encerrado e justificativa (FR-IR-03). A revogação confirmada registra ator, motivo, sequência anterior e nova.
- **I-IR-06:** o painel distingue ações executadas (`DONE`), pendentes (`PENDING`, `IN_PROGRESS`, `FAILED`) e apenas recomendadas (`RECOMMENDED`).
- **I-IR-07:** encerramento exige todas as ações críticas `DONE` ou `SKIPPED` com justificativa, comunicações registradas e `ClosureSummary`. Desde 2026-11-28 (ADR-0014), exige também que toda revogação emergencial do incidente tenha a revisão posterior concluída.
- **I-IR-08:** incidente `CLOSED` só aceita notas pós-incidente adicionais.
- **I-IR-09:** evidências são guardadas por referência e hash, com o mínimo de dados (FR-IR-06). Sem segredos, tokens ou PII desnecessária.
- **I-IR-10:** tempos-alvo são metas; atraso é registrado, nunca ocultado.
- **I-IR-11:** orientação a usuários sempre indica canal independente (FR-IR-05) e nunca pede credenciais.
- **I-IR-12:** todo sinal tem dono e termina com decisão `DECLARED`, `DISMISSED` (com justificativa) ou `MERGED` (FR-IR-07).
- **I-IR-13:** ação de revogação só fica `DONE` quando o rastreamento chega a `VERIFIED`: evento de Trust recebido e verificação pós-revogação aprovada (FR-IR-08). Complementa I-IR-04.
- **I-IR-14:** depois de `ACCEPTED_BY_TRUST`, a revogação não pode ser cancelada nem marcada `SKIPPED`; só termina em `VERIFIED` ou, excepcionalmente, em `RISK_ACCEPTED` (I-IR-18).
- **I-IR-15:** toda evidência tem hash na coleta e cadeia de custódia somente acrescentável; todo acesso gera `ACCESSED` (FR-IR-09).
- **I-IR-16:** evidências e timeline não são apagadas no encerramento; o hash é reconferido no encerramento e divergência bloqueia o encerramento.
- **I-IR-17:** encerramento como `RESOLVED` exige os critérios CL-01 a CL-08 de `specs/incident-response/design.md` §10, inclusive checkpoint de auditoria assinado (FR-IR-11). Desde o fechamento do Lote 6, exige também CL-09.
- **I-IR-18:** `RISK_ACCEPTED` só existe a partir de revogação aceita por Trust e não verificada; exige autoridade explícita de pessoa independente do comandante e do executor, justificativa, evidências, responsável, risco residual e plano. Nunca é contado ou exibido como `VERIFIED`, e o incidente que o contém só encerra como `CLOSED_WITH_ACCEPTED_RISK` (FR-IR-12).
- **I-IR-19:** `FALSE_ALARM` exige confirmação por pessoa diferente do comandante e de quem declarou (FR-IR-13).
- **I-IR-20:** o exercício envolve no mínimo três pessoas distintas; atribuição que viola SoD-IR-01 a SoD-IR-04 é rejeitada (FR-IR-14). Desde o Lote 9 (Q-IR-7): o mínimo é de quatro pessoas com `RISK_ACCEPTED` ou chave comprometida, e cinco quando o executor da revogação de chave estiver sob suspeita; SoD-IR-05 também se aplica (quem assina o checkpoint não é comandante, aprovador de risco nem confirmador de falso alarme).

## 6. Playbook de 30 minutos (catálogo de ações)
Desdobra as fases do blueprint §8. Exibido conforme FR-IR-04.

| Fase | Ação | Responsável | Meta | Critério de conclusão |
|---|---|---|---|---|
| P0 | Declarar incidente com severidade e origem | Quem detectou | 0–2 | Incidente `DECLARED` |
| P0 | Designar comandante e escriba | Quem declarou | 0–3 | `RoleAssignment` registrado |
| P0 | Abrir canal interno seguro | Comandante | 0–5 | Canal registrado na timeline |
| P0 | Preservar evidências iniciais | Líder técnico | 0–5 | `EvidenceRef` com hash |
| P1 | Validar escopo e identificadores afetados | Líder técnico | 5–10 | Lista de canais, chaves ou sessões afetados |
| P1 | Classificar severidade final | Comandante | 5–10 | Incidente `TRIAGED` |
| P1 | Congelar alterações não essenciais | Comandante | 5–10 | Registro na timeline |
| P2 | Pedir revogação de canal, chave ou sessão | Líder técnico | 10–15 | Pedido aceito por Trust |
| P2 | Confirmar nova versão do registro | Líder técnico | 10–20 | `ChannelRevoked` ou `SigningKeyRevoked` recebido; incidente `CONTAINED` |
| P2 | Notificar responsáveis internos | Líder de comunicação | 10–20 | `CommunicationRecord` aprovado |
| P3 | Orientar usuários por canal independente | Líder de comunicação | 20–25 | Comunicação aprovada e registrada |
| P3 | Acompanhar impacto e registrar decisões | Comandante | 20–30 | Entradas de decisão na timeline |
| P3 | Planejar recuperação | Comandante | 25–30 | Incidente `RECOVERING` com plano registrado |

## 7. Domain Services
- `PlaybookScheduler`: instancia ações a partir do `PlaybookTemplate` e calcula atrasos em relação a `declared_at`.
- `ClosurePolicy`: valida I-IR-07.
- `EscalationPolicy`: sugere escalonamento por severidade, atraso ou novo achado; a decisão é humana.

## 8. Repositories e Ports
| Port | Tipo | Responsabilidade |
|---|---|---|
| `IncidentRepository`, `PlaybookRepository` | Repositório | Persistência |
| `TrustRevocationPort` | Saída | Chama `RevocationCommands` de Trust com chave de idempotência `incident_id + action_id` |
| `FindingQueryPort` | Saída | Leitura de achados de Security Assurance para correlação |
| `EvidenceStorePort` | Saída | Guardar artefatos com hash |
| `NotificationPort` | Saída | No MVP só registra; não envia mensagens reais |
| `ClockPort`, `AuditPort`, `EventPublisherPort` | Saída (Shared Kernel) | |

## 9. Domain Events
| Evento | Dados mínimos |
|---|---|
| `IncidentDeclared` | `incident_id`, severidade, origem, horário |
| `IncidentRoleAssigned` | `incident_id`, papel, pessoa (identificador interno) |
| `IncidentActionRecorded` | `incident_id`, `action_id`, status anterior e novo |
| `RevocationRequested` | `incident_id`, `action_id`, alvo (`entry_id` ou `key_id`) |
| `IncidentEscalated` | `incident_id`, severidade anterior e nova, motivo |
| `CommunicationRecorded` | `incident_id`, público, canal, template |
| `IncidentClosed` | `incident_id`, resultado (`RESOLVED`, `CLOSED_WITH_ACCEPTED_RISK` ou `FALSE_ALARM`), duração |

Classificação do Lote 7 (Q-INT-2): `IncidentDeclared` e `IncidentClosed` são eventos de integração pela outbox, consumidos pela projeção de incidentes ativos de Trust (ADR-0017); os dados publicados se limitam a `incident_id`, severidade, horário e resultado. `IncidentRoleAssigned`, `IncidentActionRecorded`, `RevocationRequested`, `IncidentEscalated` e `CommunicationRecorded` são entradas locais de timeline e auditoria.

Retentativa (ADR-0017): quando Trust responde `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED`, Incident Response mantém a ação em `REQUESTED` e repete o pedido com a mesma chave de idempotência; persistência do erro além do prazo de retentativa gera sugestão de escalonamento.

## 10. Casos de uso
| ID | Caso de uso | Ator | Requisitos |
|---|---|---|---|
| UC-IR-01 | Declarar incidente | `INCIDENT_RESPONDER` | FR-IR-01 |
| UC-IR-02 | Atribuir ou trocar papel | `INCIDENT_COMMANDER` | I-IR-02 |
| UC-IR-03 | Triar incidente | `INCIDENT_COMMANDER` | FR-IR-04 |
| UC-IR-04 | Atualizar ação | Responsável pela ação | FR-IR-02, I-IR-06 |
| UC-IR-05 | Pedir revogação | `INCIDENT_COMMANDER` | FR-IR-03 |
| UC-IR-06 | Preservar evidência | `INCIDENT_RESPONDER` | FR-IR-06 |
| UC-IR-07 | Registrar comunicação | `INCIDENT_RESPONDER` com aprovação do comandante | FR-IR-05 |
| UC-IR-08 | Escalar incidente | `INCIDENT_COMMANDER` | |
| UC-IR-09 | Encerrar incidente | `INCIDENT_COMMANDER` | I-IR-07 |
| UC-IR-10 | Consultar painel e timeline | `INCIDENT_RESPONDER`, `AUDITOR` | FR-IR-04 |
| UC-IR-11 | Correlacionar achado | `INCIDENT_COMMANDER` | Context Map |
| UC-IR-12 | Registrar sinal | `INCIDENT_RESPONDER` ou sistema | FR-IR-07 |
| UC-IR-13 | Triar sinal (declarar, descartar, anexar) | `INCIDENT_RESPONDER` ou `INCIDENT_COMMANDER` | FR-IR-07, I-IR-12 |
| UC-IR-14 | Verificar revogação | Sistema ou líder técnico | FR-IR-08, I-IR-13 |
| UC-IR-15 | Registrar custódia e exportar pacote de evidências | `INCIDENT_RESPONDER` (custódia); `INCIDENT_COMMANDER` ou `AUDITOR` (exportação) | FR-IR-09, I-IR-15 |
| UC-IR-16 | Registrar revisão pós-incidente | `INCIDENT_COMMANDER` | FR-IR-11 |
| UC-IR-17 | Propor e aprovar aceitação de risco de revogação não verificada | Proposta: `INCIDENT_COMMANDER`; aprovação: `PUBLISHER` ou `KEY_CUSTODIAN` independente | FR-IR-12, I-IR-18 |
| UC-IR-18 | Confirmar falso alarme | `INCIDENT_COMMANDER` diferente do comandante do incidente e de quem declarou | FR-IR-13, I-IR-19 |

## 11. Regras de autorização
- Todas as operações exigem sessão administrativa (ADR-0011). Não há acesso público.
- O pedido de revogação é checado duas vezes: Incident Response exige `INCIDENT_COMMANDER`, e Trust exige `PUBLISHER` ou `KEY_CUSTODIAN` para o mesmo ator. Sem os dois, o backend rejeita (critério de aceite da spec).
- `AUDITOR` lê tudo e não escreve.

## 12. Tratamento de falhas
| Situação | Resultado |
|---|---|
| Trust indisponível ao pedir revogação | Ação `FAILED` com motivo; nova tentativa idempotente; nunca `DONE` |
| Confirmação de revogação não chega no tempo-alvo | Ação permanece `IN_PROGRESS`, atraso registrado, `EscalationPolicy` sugere escalonamento |
| Ator sem papel | Rejeição `FORBIDDEN` registrada na auditoria |
| Tentativa de editar timeline | Rejeição; somente nova entrada de correção |
| Encerramento com ação crítica pendente | Rejeição `CLOSURE_BLOCKED` com lista de pendências |
| Armazenamento de evidência indisponível | Registro na timeline de que a evidência não foi preservada, com motivo |
| Verificação pós-revogação sem sucesso no prazo | `REVOCATION_NOT_VERIFIED`, escalonamento sugerido, encerramento bloqueado |
| Hash de evidência divergente | `INTEGRITY_MISMATCH`, encerramento bloqueado, novo sinal `SEV1` |
| Custodiante de auditoria indisponível no encerramento | `CHECKPOINT_PENDING`; incidente permanece `RECOVERING` |
| Aceitação de risco incompleta | `RISK_ACCEPTANCE_INCOMPLETE` |
| Aprovação, confirmação ou atribuição por pessoa impedida | `SOD_CONFLICT` |
| Menos de três pessoas no encerramento | `TEAM_MINIMUM_NOT_MET` |

## 13. Critérios de aceite (planned)
- **AC-IR-01:** ação administrativa sem papel é rejeitada no backend.
- **AC-IR-02:** revogação registra ator, motivo, versão anterior e nova versão.
- **AC-IR-03:** o painel distingue ações executadas, pendentes e apenas recomendadas.
- **AC-IR-04:** ação de revogação só fica `DONE` após `ChannelRevoked` ou `SigningKeyRevoked`.
- **AC-IR-05:** timeline não aceita edição nem remoção.
- **AC-IR-06:** o roteiro P0 a P3 é exibido com responsáveis e tempos-alvo.
- **AC-IR-07:** orientação ao usuário cita canal independente e não pede credenciais.
- **AC-IR-08:** encerramento com ação crítica pendente é bloqueado.
- **AC-IR-09:** sinal sem dono ou sem decisão aparece como pendente; `DISMISSED` sem justificativa é rejeitado.
- **AC-IR-10:** revogação só fica `DONE` após evento de Trust e verificação pós-revogação aprovada; cancelamento após `ACCEPTED_BY_TRUST` é rejeitado.
- **AC-IR-11:** encerramento com revogação em `REQUESTED`, `ACCEPTED_BY_TRUST`, `CONFIRMED` ou `FAILED` é bloqueado com o motivo.
- **AC-IR-12:** coleta de evidência registra hash e entrada `COLLECTED`; dados de terceiros desnecessários não são armazenados.
- **AC-IR-13:** toda leitura de evidência gera `ACCESSED`; hash divergente gera `INTEGRITY_MISMATCH` e bloqueia o encerramento.
- **AC-IR-14:** o resumo mostra meta e tempo registrado por fase; nenhum texto afirma que a meta de 30 minutos foi demonstrada sem exercício registrado.
- **AC-IR-15:** cada critério CL-01 a CL-08 bloqueia o encerramento quando não atendido; todos atendidos permitem `RESOLVED`. Desde o fechamento do Lote 6, CL-09 também é exigido.
- **AC-IR-16:** aceitação de risco sem algum item obrigatório, ou aprovada pelo comandante ou pelo executor, é rejeitada; transição para `RISK_ACCEPTED` só a partir de estado posterior ao aceite de Trust.
- **AC-IR-17:** incidente com `RISK_ACCEPTED` só encerra como `CLOSED_WITH_ACCEPTED_RISK`; painel, métricas e exportações nunca o apresentam como `VERIFIED` ou `RESOLVED`.
- **AC-IR-18:** `FALSE_ALARM` confirmado pelo comandante ou por quem declarou é rejeitado.
- **AC-IR-19:** encerramento com menos de três pessoas é bloqueado (`TEAM_MINIMUM_NOT_MET`); atribuição em conflito de segregação é rejeitada (`SOD_CONFLICT`).
- **AC-IR-20 (Lote 9, Q-IR-7):** encerramento abaixo do mínimo do cenário (quatro com `RISK_ACCEPTED` ou chave comprometida, cinco com executor sob suspeita) é bloqueado; checkpoint submetido pelo comandante, pelo aprovador de risco ou pelo confirmador de falso alarme é rejeitado (SoD-IR-05); custodiante indisponível mantém `CHECKPOINT_PENDING`, sem caminho alternativo.

## 14. Integrações
- **Trust & Identity:** Customer/Supplier. Incident Response chama `RevocationCommands` e escuta `ChannelRevoked` e `SigningKeyRevoked`. Sem ACL, porque os termos de revogação são os mesmos nos dois contextos.
- **Security Assurance:** consome eventos de achados e `FindingQueryPort` para correlação.
- **Trust & Identity (sinal):** `RollbackDetected` pode embasar a declaração manual de um incidente; a declaração não é automática no MVP.
