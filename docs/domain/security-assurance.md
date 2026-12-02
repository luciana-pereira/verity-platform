# Domínio — Security Assurance

> **Nota normativa (2026-12-02):** Edital nº 01/2026, **Versão 2** (30/11/2026), itens 4.5 e 20.2 e Anexo I - D-10. A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. Onde este documento mencionar "laboratório oficial", `pending official lab` ou "alvo da organização" (texto da Versão 1, que não é mais regra), leia-se o laboratório da equipe (OWASP Juice Shop por digest, em `lab/`); isso não é bloqueio. Ver ADR-0006 e D-D10-1 em `docs/architecture/decision-register.md`.

- Status: **planned**. Laboratório: da equipe (OWASP Juice Shop isolado; ver a nota normativa acima). Nenhum elemento deste documento está implementado.
- Referências: `docs/architecture/blueprint.md` §7 e §9, ADR-0006, `specs/security-lab/requirements.md` (FR-LAB-01 a FR-LAB-05), `docs/security/security-controls.md`, `docs/security/threat-model.md`, `docs/delivery/engineering-rules.md` §6.
- O catálogo de controles de autenticação, autorização, sessões, validação, segredos, logs e limites é detalhado no Lote 5; aqui só se modela como controles e evidências são registrados.

## 1. Objetivo e limites
**Objetivo:** registrar, de forma rastreável, a autorização do laboratório, os achados de segurança, suas correções, os testes de regressão e as evidências, além do status de cada controle de segurança da própria VERITY.

**Dentro do contexto:** autorização e escopo do laboratório, ciclo de vida de achados, evidências com hash e commit, status de controles e visão pública sanitizada para avaliadores.

**Fora do contexto:** executar ataques a partir da aplicação, hospedar o alvo vulnerável, testar sistemas da Glina, de terceiros ou de outras equipes, e criar alvo substituto sem confirmação formal (ADR-0006).

Os testes ocorrem fora da aplicação, por pessoas ou harness no ambiente isolado do laboratório. Security Assurance registra resultados e evidências.

## 2. Linguagem ubíqua
| Termo | Significado |
|---|---|
| Laboratório | Aplicação fictícia própria ou de treinamento open source (hoje o OWASP Juice Shop por digest, em `lab/`), montada e executada pela própria equipe em ambiente isolado (Edital Versão 2, item 4.5). Não existe laboratório oficial da organização. |
| Autorização de laboratório | Registro de origem, concedente, data, escopo e status do alvo. |
| Alvo autorizado | Cópia local e isolada do laboratório, identificada por URL de origem e commit. |
| Origem do achado | `LAB` (alvo oficial autorizado) ou `SELF` (a própria VERITY em ambiente local). |
| Achado (Finding) | Vulnerabilidade observada com pré-condições, reprodução e impacto demonstrado. |
| Impacto demonstrado | Efeito reproduzido no ambiente; distinto de impacto teórico. |
| Causa raiz | Defeito específico de código, configuração ou processo que permitiu o achado. |
| Correção (Remediation) | Mudança aplicada, identificada por commit. |
| Teste de regressão | Teste automatizado que falha antes da correção e passa depois. |
| Evidência | Artefato verificável (saída de teste, log, comando, diff, captura) com hash, commit, ambiente e horário. |
| Controle de segurança | Medida da VERITY ligada a ameaça e requisito (OWASP ASVS 5.0.0 como catálogo). |
| Status de controle | `planned`, `partial`, `implemented`, `not_applicable`, `pending official lab`. |

## 3. Entidades e Value Objects
**Entidades**
- `Evidence`: `evidence_id`, tipo (`TEST_RUN`, `COMMAND_OUTPUT`, `LOG_EXCERPT`, `DIFF`, `SCREENSHOT`, `DOCUMENT`), `artifact_hash` (SHA-256), `commit`, `environment`, `captured_at`, `command`, `sanitized` (sim/não). Imutável após registro.
- `RegressionTest`: identificador do teste, resultado antes e depois, evidências.

**Value Objects**
- `AuthorizationStatus` (`PENDING`, `CONFIRMED`, `REVOKED`, `EXPIRED`), `AuthorizationSource` (documento ou mensagem oficial, concedente, data), `Scope` (o que pode e não pode ser testado).
- `TargetRef` (URL de origem, commit, versão), `EnvironmentRef` (descrição do ambiente isolado e versões).
- `FindingId`, `FindingOrigin` (`LAB`, `SELF`), `Severity` (qualitativa; vetor CVSS 4.0 opcional), `Reproduction` (pré-condições e passos), `RootCause`, `Impact` (demonstrado), `RemediationRef` (commit, descrição).
- `ControlId`, `RequirementRef` (por exemplo, item ASVS), `ControlStatus`.

## 4. Agregados e Aggregate Roots
| Agregado | Root | Conteúdo | Fronteira de consistência |
|---|---|---|---|
| Engajamento de laboratório | `LabEngagement` | Autorização, alvo, ambiente, evidência de isolamento | Nenhum achado `LAB` sem autorização `CONFIRMED` |
| Achado | `Finding` | Reprodução, impacto, causa raiz, correção, testes de regressão, referências a evidências | Ciclo de vida e exigências de evidência |
| Controle | `SecurityControl` | Requisitos, ameaças, status, referências a evidências | Status `implemented` só com evidência |

Ciclo de vida do `Finding`: `DRAFT → REPRODUCED → REMEDIATION_PROPOSED → FIXED → VERIFIED`, com saídas `NOT_REPRODUCIBLE` e `REJECTED` (ambas com justificativa).

## 5. Invariantes de negócio
- **I-SA-01:** enquanto `LabEngagement` estiver `PENDING`, nenhum `Finding` de origem `LAB` pode ser criado e o status exibido é `pending official lab`.
- **I-SA-02:** `PENDING → CONFIRMED` exige `AuthorizationSource` completa e `Scope` definido. Alternativa ao laboratório oficial só com confirmação formal de que o desafio permite (FR-LAB-05).
- **I-SA-03:** o primeiro achado `LAB` exige evidência de isolamento de rede, volumes, banco e credenciais (FR-LAB-02).
- **I-SA-04:** `REPRODUCED` exige reprodução local documentada. Saída de scanner sozinha não basta.
- **I-SA-05:** `VERIFIED` exige teste de regressão com resultado falho antes da correção e aprovado depois, ambos ligados a commits.
- **I-SA-06:** evidência só é aceita com hash, commit, ambiente, horário e marcação de sanitização. Evidência com segredo ou dado real é rejeitada.
- **I-SA-07:** controle só passa a `implemented` com pelo menos uma evidência reproduzível vinculada. Rebaixar status não exige evidência.
- **I-SA-08:** achados `SELF` só são executados contra instância local da VERITY.
- **I-SA-09:** a visão pública mostra apenas evidências marcadas como sanitizadas.

## 6. Domain Services
- `FindingLifecyclePolicy`: valida transições do `Finding` conforme I-SA-04 e I-SA-05.
- `ControlStatusPolicy`: valida mudanças de status conforme I-SA-07.
- `AuthorizationPolicy`: valida I-SA-01 a I-SA-03.

## 7. Repositories e Ports
| Port | Tipo | Responsabilidade |
|---|---|---|
| `LabEngagementRepository`, `FindingRepository`, `SecurityControlRepository` | Repositório | Persistência dos agregados |
| `EvidenceStorePort` | Saída | Guardar artefatos e calcular hash; conteúdo fora do banco principal |
| `LabResultImporterPort` | Entrada (ACL) | Traduzir resultados do harness do laboratório para `Finding` e `Evidence`. Formato pendente até o laboratório ser confirmado |
| `SecretScannerPort` | Saída | Checar artefatos antes de aceitar (I-SA-06) |
| `ClockPort`, `AuditPort`, `EventPublisherPort` | Saída (Shared Kernel) | |

## 8. Domain Events
| Evento | Dados mínimos |
|---|---|
| `LabAuthorizationRecorded` | `engagement_id`, status, fonte resumida |
| `SecurityFindingRecorded` | `finding_id`, origem, severidade, componente afetado |
| `FindingRemediated` | `finding_id`, commit da correção |
| `FindingVerified` | `finding_id`, teste de regressão, commits antes e depois |
| `SecurityControlStatusChanged` | `control_id`, status anterior e novo, evidência |

Eventos não incluem payloads de exploração, segredos ou credenciais do laboratório.

Classificação do Lote 7 (Q-INT-2): `SecurityFindingRecorded` e `FindingRemediated` são eventos de integração pela outbox, consumidos por Incident Response; `LabAuthorizationRecorded`, `FindingVerified` e `SecurityControlStatusChanged` são registros locais de auditoria, e a projeção pública de evidências é atualizada na mesma transação.

## 9. Casos de uso
| ID | Caso de uso | Ator | Requisitos |
|---|---|---|---|
| UC-SA-01 | Registrar autorização do laboratório (hoje permanece `PENDING`) | `ADMIN` | FR-LAB-01, FR-LAB-05 |
| UC-SA-02 | Registrar evidência de isolamento | `SECURITY_ANALYST` | FR-LAB-02 |
| UC-SA-03 | Registrar achado | `SECURITY_ANALYST` | FR-LAB-03 |
| UC-SA-04 | Anexar evidência | `SECURITY_ANALYST` | FR-LAB-03 |
| UC-SA-05 | Registrar correção | `SECURITY_ANALYST` | FR-LAB-03 |
| UC-SA-06 | Verificar regressão | `SECURITY_ANALYST` | FR-LAB-03, critério antes/depois |
| UC-SA-07 | Atualizar status de controle | `SECURITY_ANALYST` | `security-controls.md` |
| UC-SA-08 | Consultar evidências públicas | Avaliador (público) | Critérios de aceite da spec |

## 10. Regras de autorização
- UC-SA-01: `ADMIN`, com o documento de autorização anexado.
- UC-SA-02 a UC-SA-07: `SECURITY_ANALYST`. Verificação de regressão por pessoa diferente de quem corrigiu é desejável.
- UC-SA-08: público, somente leitura, somente conteúdo sanitizado.
- `AUDITOR`: leitura completa, sem escrita.

## 11. Tratamento de falhas
| Situação | Resultado |
|---|---|
| Tentativa de achado `LAB` com laboratório `PENDING` | Rejeição `LAB_NOT_AUTHORIZED` |
| Evidência sem hash, commit ou ambiente | Rejeição `EVIDENCE_INCOMPLETE` |
| Segredo detectado no artefato | Rejeição `EVIDENCE_CONTAINS_SECRET`; artefato não é armazenado |
| Teste de regressão sem falha antes da correção | Achado não avança para `VERIFIED` (`REGRESSION_NOT_DEMONSTRATED`) |
| Armazenamento de evidência indisponível | Operação falha sem registro parcial |
| Formato de importação desconhecido | Rejeição; importação manual documentada |

## 12. Critérios de aceite (planned)
- **AC-SA-01:** com laboratório `PENDING`, a interface mostra `pending official lab` e não exibe achados `LAB`.
- **AC-SA-02:** origem e autorização do alvo ficam registradas antes do primeiro achado `LAB`.
- **AC-SA-03:** achado `VERIFIED` tem teste de regressão com evidência falha antes e aprovada depois, ligada a commits.
- **AC-SA-04:** controle `implemented` sem evidência é rejeitado.
- **AC-SA-05:** evidência com padrão de segredo é rejeitada.
- **AC-SA-06:** a visão pública não expõe evidência não sanitizada.

## 13. Integrações
- **Incident Response:** publica `SecurityFindingRecorded` e `FindingRemediated` com schema versionado; Incident Response pode correlacionar um achado a um incidente. Security Assurance não depende de Incident Response.
- **Laboratório oficial:** sistema externo e não confiável atrás de ACL (`LabResultImporterPort`). Sem rede, volume, banco ou credencial compartilhados.
- **Demais contextos:** sem chamadas em tempo de execução. Achados `SELF` referenciam componentes por nome e commit.