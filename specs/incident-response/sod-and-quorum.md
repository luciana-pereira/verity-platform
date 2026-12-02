# Segregação de funções e composição mínima
**Status:** especificação. **Nenhuma regra deste documento está implementada.** Tudo está `BLOCKED` ou `NOT_IMPLEMENTED` (ver "Estado de implementação"). Regras documentadas não significam controles implementados.

## Princípios
Validar SoD no backend; contar pessoas distintas; não criar bypass; distinguir equipe mínima de aprovação dupla; não afirmar RBAC/identidade/step-up implementados sem evidência.

## Composição mínima
| Cenário | Pessoas distintas |
|---|---:|
| Fluxo padrão | 3 |
| `RISK_ACCEPTED` ou chave comprometida | 4 |
| Executor de revogação sob suspeita | 5 |

Base: FR-IR-14 e Q-IR-6/Q-IR-7. Confirmar as condições exatas nos documentos normativos antes dos testes.

## Papéis
| Papel | Limite/responsabilidade |
|---|---|
| Incident Commander | Coordena a resposta; restrições de independência aplicam-se ao falso alarme e checkpoint. |
| Scribe | Registra cronologia, decisões e comunicações. |
| Reviewer | Revisão independente quando exigida; não equivale automaticamente a signatário. |
| Risk Approver | Aprova risco residual conforme independência e step-up aplicáveis. |
| False Alarm Confirmer | Confirma falso alarme independentemente de comandante e declarante. |
| Revocation Executor | Executa ação autorizada; sujeito a conflitos/suspeita. |
| `AUDIT_CUSTODIAN` | Único papel autorizado a submeter assinatura de checkpoint CT-02. |
| `AUDITOR` | Leitura; não submete assinatura. |

## Restrições explícitas
- `AUDIT_CUSTODIAN` não acumula com `KEY_CUSTODIAN` nem `ADMIN` (SoD-07).
- Signatário do checkpoint de encerramento não pode ser Commander, Risk Approver ou False Alarm Confirmer.
- Falso alarme exige pessoa distinta de Commander e declarante.
- Rejeitar equipe abaixo do mínimo aplicável.
- Distinguir mínimo de pessoas da aprovação dupla definida na ADR-0014.
- Não inventar incompatibilidades adicionais sem fonte aprovada.

## Dependências e testes
Aplicação depende de identidade, grants/roles, sessão e step-up conforme decisões aplicáveis. Q-SEC-1..4 devem ser rastreadas. Testar acúmulos proibidos, signatário incompatível, falso alarme conflitado, equipe insuficiente e pessoas distintas.

## Estado de implementação

Verificado no código em 2026-12 (leitura do repositório): **não existem** `Principal`, sessões, CSRF, concessão de papéis (`shared_role_grants`), reautenticação (step-up), perfil de auditoria no Offline Signer nem assinatura de checkpoint (`shared_audit_checkpoints.signature` é sempre nulo). Por isso nada abaixo foi implementado, e nenhuma simulação foi criada.

| Regra ou controle | Origem | Estado | Bloqueio |
|---|---|---|---|
| Papéis `INCIDENT_RESPONDER`, `INCIDENT_COMMANDER`, `AUDITOR`, `AUDIT_CUSTODIAN` e catálogo de papéis | `context-map.md`, Q-SEC-5 | `BLOCKED` | Sem identidade, sessão nem concessão de papéis (ADR-0011 planejado). |
| SoD-07: `AUDIT_CUSTODIAN` não acumula `KEY_CUSTODIAN` nem `ADMIN` (`SOD_CONFLICT` no backend) | Q-SEC-5, CN-33 | `BLOCKED` | Depende de `shared_role_grants` e da atribuição de papéis. |
| `AUDIT_CUSTODIAN` é o único que submete o checkpoint de auditoria; `AUDITOR` só lê | Q-SEC-5, ADR-0012 (nota) | `BLOCKED` | Depende de papéis e do Offline Signer com perfil de auditoria (`signer/`: perfis de chave de auditoria não implementados). |
| SoD-IR-01 (falso alarme), SoD-IR-02 (aprovação de risco), SoD-IR-03 (revisão emergencial), SoD-IR-04 e SoD-IR-05 (signatário do checkpoint) | `design.md` §4.1 | `NOT_IMPLEMENTED` | Dependem de `FALSE_ALARM`, `RISK_ACCEPTED`, revogação emergencial e checkpoint, que não existem. |
| Equipe mínima de 3, 4 ou 5 pessoas distintas (CL-09) | FR-IR-14, Q-IR-6, Q-IR-7 | `NOT_IMPLEMENTED` | Depende de atribuição de papéis por pessoa e dos atributos do cenário (chave comprometida, `RISK_ACCEPTED`, executor sob suspeita), que não estão modelados. |
| Aprovação dupla (ADR-0014) e revogação emergencial com revisão posterior | ADR-0014 | `BLOCKED` | Trust não tem publicação, aprovação nem revogação. |
| Step-up (reautenticação recente) | P-SEC-03 | `BLOCKED` | Parâmetro de Q-SEC-4, ainda aberto; sem sessões. |
| MFA para papéis privilegiados; aprovação de um segundo `ADMIN` | Q-SEC-1, Q-SEC-2 | `BLOCKED` | Questões abertas. |
| Break-glass | Q-IR-7 | não existe, por decisão | Proibido no MVP; um custodiante indisponível deixa a ação pendente. |

"Quórum" é usado aqui para o **mínimo de pessoas distintas do exercício** (CL-09). É diferente da **aprovação dupla** de publicação, alteração de confiança e rotação (ADR-0014), que exige duas pessoas diferentes para preparar e aprovar um mesmo documento.

O módulo implementado hoje (registro, transição e timeline de incidentes) **não** aplica nenhuma regra desta página: o ator da auditoria é o identificador técnico `system:incident-response`, e a API administrativa não tem autenticação (ver `implementation-status.md`).
