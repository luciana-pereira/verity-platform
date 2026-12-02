# Design — Security Assurance e controles da plataforma

> **Nota normativa (2026-12-02):** Edital nº 01/2026, **Versão 2** (30/11/2026), itens 4.5 e 20.2 e Anexo I - D-10. A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. Onde este documento mencionar "laboratório oficial", `pending official lab` ou "alvo da organização" (texto da Versão 1, que não é mais regra), leia-se o laboratório da equipe (OWASP Juice Shop por digest, em `lab/`); isso não é bloqueio. Ver ADR-0006 e D-D10-1 em `docs/architecture/decision-register.md`.

- Status: **planned**. Laboratório: da equipe (OWASP Juice Shop isolado; ver a nota normativa acima). Nenhum controle deste documento está implementado; especificar um controle ou planejar um teste não o torna implementado.
- Requisitos: `specs/security-lab/requirements.md` (FR-LAB-01 a FR-LAB-05); requisitos de outros contextos citados por ID.
- Domínio: `docs/domain/security-assurance.md` (UC-SA, I-SA, AC-SA); papéis em `docs/architecture/context-map.md`.
- Decisões: ADR-0006, ADR-0009, ADR-0010, ADR-0011 (nota de 2026-11-28), ADR-0012 (nota de 2026-11-28), ADR-0013, ADR-0014; `docs/architecture/decision-register.md`.
- Matriz de controles: `docs/security/security-controls.md` (SC-01 a SC-33). Ameaças: `docs/security/threat-model.md` (T-01 a T-43). Chaves: `docs/security/key-management.md`.
- Parâmetros P-SEC são valores iniciais de projeto, configuráveis e sujeitos a teste; não são garantias.

Restrições permanentes deste contexto:
- Não testar, escanear ou explorar a plataforma do organizador, outros participantes ou terceiros.
- Não substituir o laboratório oficial por outro ambiente sem autorização expressa e documentada (ADR-0006, FR-LAB-05).
- Não instalar scanners sem tarefa aprovada.

## Parte A — Security Assurance

### A.1 Escopo e objetivos
| Objetivo | Como é atendido |
|---|---|
| Demonstrar, com evidência reproduzível, achados e correções no laboratório oficial | Ciclo de achado (A.5) com teste de regressão antes e depois (A.7) |
| Manter o estado dos controles da VERITY verificável | Matriz SC em `security-controls.md` com status documental (Parte I) |
| Evitar alegações sem evidência | Nenhum controle ou achado muda de status sem evidência vinculada (I-SA-05, I-SA-07) |

Fora do escopo: testes em sistemas externos, certificação, conformidade formal com OWASP ASVS (usado apenas como catálogo de referência).

### A.2 Limites de confiança
| Fronteira | Descrição | Regra |
|---|---|---|
| TB-5 | Aplicação principal ↔ laboratório isolado | Nenhuma rede, volume, banco ou credencial compartilhada; resultados entram só por importação manual via ACL (`LabResultImporterPort`) |
| TB-6 | Código e dependências ↔ CI | Auditoria de dependências e varredura de segredos no pipeline (SC-24) |
| Interna | Evidence store ↔ visão pública | Só evidências sanitizadas chegam à projeção pública (CQ-02, I-SA-09) |

### A.3 Laboratório oficial e disponibilidade
- Estado atual: laboratório da equipe ativo em `lab/` (Edital Versão 2, item 4.5). Não existe repositório oficial da organização, e isso não é bloqueio.
- Enquanto pendente: documentação, modelo de achado, harness não ofensivo e separação de infraestrutura podem avançar (`docs/delivery/engineering-rules.md` §6). Nenhum alvo vulnerável é criado e nenhum teste ofensivo é executado.
- Transição para `CONFIRMED` (UC-SA-01, I-SA-02) exige: fonte oficial (documento ou mensagem do organizador), concedente, data, escopo permitido e proibido, versão ou commit do alvo, registrados por `ADMIN`.
- Primeiro achado `LAB` exige evidência de isolamento (UC-SA-02, I-SA-03).
- A interface mostra `pending official lab` e não exibe achados `LAB` enquanto o estado não muda (AC-SA-01).

### A.4 Separação entre testes `LAB` e `SELF`
| Aspecto | `LAB` | `SELF` |
|---|---|---|
| Alvo | Cópia local e isolada do laboratório oficial | Instância local da própria VERITY (`local-dev` ou `test`) |
| Autorização | Registro `CONFIRMED` obrigatório | Implícita, por ser o próprio sistema, somente em ambiente local |
| Estado atual | Bloqueado (`pending official lab`) | Permitido |
| Ambiente proibido | Qualquer outro alvo | `demo-public` e qualquer sistema de terceiros |
| Rede | `lab_net` isolada | Ambiente local, sem tráfego para fora |
| Evidência | Commit do alvo, ambiente, isolamento, antes e depois | Commit da VERITY, ambiente, antes e depois |

### A.5 Gestão de achados
Ciclo de vida definido em `docs/domain/security-assurance.md` §4: `DRAFT → REPRODUCED → REMEDIATION_PROPOSED → FIXED → VERIFIED`, com `NOT_REPRODUCIBLE` e `REJECTED`.

Escala de severidade (proposta Q-SEC-6): `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `INFORMATIONAL`, qualitativa e justificada pelo impacto demonstrado; vetor CVSS 4.0 opcional.

| Campo obrigatório do achado | Exigência |
|---|---|
| Identificador, origem (`LAB`/`SELF`), componente | Desde `DRAFT` |
| Pré-condições e passos de reprodução no ambiente autorizado | Para `REPRODUCED` (I-SA-04) |
| Impacto demonstrado (não teórico) e severidade | Para `REPRODUCED` |
| Causa raiz | Para `REMEDIATION_PROPOSED` |
| Correção com commit | Para `FIXED` |
| Teste de regressão com falha antes e aprovação depois | Para `VERIFIED` (I-SA-05) |

Saída de scanner não basta para `REPRODUCED`. Passos de reprodução descrevem o ambiente autorizado e não são publicados na visão pública quando permitirem uso contra terceiros.

### A.6 Evidências reproduzíveis
Cada evidência (I-SA-06) registra: tipo, hash SHA-256 do artefato, commit, ambiente (versões de sistema, runtime e dependências), horário, comando executado e marcação de sanitização. Regras:
- Logs de teste e saídas de comando são evidência primária; capturas de tela são complementares (`docs/testing/test-strategy.md`).
- Artefato com padrão de segredo é rejeitado (`EVIDENCE_CONTAINS_SECRET`) e não é armazenado.
- Evidência é imutável; correção gera nova evidência.

### A.7 Correções e testes de regressão
1. Escrever o teste que reproduz o achado e confirmar que **falha** no commit anterior à correção.
2. Aplicar a correção num commit identificado.
3. Executar o mesmo teste e confirmar que **passa**.
4. Registrar as duas execuções como evidência (UC-SA-06).
5. Manter o teste na suíte permanente; ele não pode ser removido sem justificativa auditada.

Verificação por pessoa diferente de quem corrigiu é desejável (`docs/domain/security-assurance.md` §10).

### A.8 Critérios de encerramento
| Item | Encerra quando |
|---|---|
| Achado | `VERIFIED` com evidência antes e depois; ou `NOT_REPRODUCIBLE`/`REJECTED` com justificativa e revisão |
| Engajamento de laboratório | Todos os achados encerrados, evidências sanitizadas publicadas, isolamento desfeito sem resíduos, relatório final com limites |
| Controle `implemented` | Evidência reproduzível vinculada e teste na suíte (Parte I) |

### A.9 Riscos residuais
- O laboratório pode não ser disponibilizado a tempo; o módulo permanece `pending official lab` e isso é comunicado sem alegação de cumprimento.
- Testes `SELF` cobrem só o que foi planejado; ausência de achado não prova ausência de vulnerabilidade.
- Sem auditoria independente; não há certificação.

## Parte B — Autenticação e autorização

### B.1 Identidade dos operadores
- Contas locais individuais, sem contas compartilhadas nem contas de serviço no MVP.
- Identificador de login sem dado pessoal (nome de usuário escolhido, não e-mail), proposta para Q-DM-2.
- Senha com Argon2id (P-SEC-07) e comprimento mínimo P-SEC-06; sem regras de composição forçada; senha nunca registrada em log.
- MFA por TOTP proposto como obrigatório para `PUBLISHER`, `KEY_CUSTODIAN` e `ADMIN` (Q-SEC-1). A escolha de biblioteca fica para a implementação.
- Primeira conta `ADMIN` criada por comando local de bootstrap, com código de uso único, disponível apenas em `local-dev`; nunca por rota HTTP aberta.
- Redefinição de senha só por outro `ADMIN`, com troca obrigatória no próximo login e revogação de todas as sessões; sem redefinição por e-mail no MVP.
- Desativar a conta revoga todas as sessões imediatamente.

### B.2 Papéis e permissões
Catálogo de papéis em `docs/architecture/context-map.md`. Matriz de permissões (✔ permitido; ✖ negado; "2ª" = só como segunda pessoa):

| Operação | Anônimo | `OPERATOR` | `PUBLISHER` | `KEY_CUSTODIAN` | `INCIDENT_RESPONDER` | `INCIDENT_COMMANDER` | `SECURITY_ANALYST` | `AUDITOR` | `ADMIN` |
|---|---|---|---|---|---|---|---|---|---|
| Verificar identificador e mensagem (UC-TR-01, UC-TR-10) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Analisar transação (UC-TX-01 a 04) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Preparar pedido de publicação (UC-TR-02) | ✖ | ✔ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ |
| Aprovar publicação (UC-TR-11) | ✖ | ✖ | 2ª | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ |
| Submeter assinatura do registro (UC-TR-12) | ✖ | ✖ | ✖ | ✔ | ✖ | ✖ | ✖ | ✖ | ✖ |
| Revogar entrada (UC-TR-04, normal ou emergencial) | ✖ | ✖ | ✔ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ |
| Alterar confiança e rotacionar chave (UC-TR-05) | ✖ | ✖ | ✖ | ✔ e 2ª | ✖ | ✖ | ✖ | ✖ | ✖ |
| Revogar chave (UC-TR-06) | ✖ | ✖ | ✖ | ✔ | ✖ | ✖ | ✖ | ✖ | ✖ |
| Revisar revogação emergencial (UC-TR-13) | ✖ | ✖ | 2ª | 2ª | ✖ | ✖ | ✖ | ✖ | ✖ |
| Aprovar aceitação de risco de revogação não verificada (UC-IR-17, decisão Q-IR-2) | ✖ | ✖ | 2ª | 2ª | ✖ | ✖ | ✖ | ✖ | ✖ |
| Confirmar falso alarme (UC-IR-18, decisão Q-IR-3) | ✖ | ✖ | ✖ | ✖ | ✖ | 2ª | ✖ | ✖ | ✖ |
| Declarar incidente, registrar ação, evidência e comunicação (UC-IR-01, 04, 06, 07) | ✖ | ✖ | ✖ | ✖ | ✔ | ✔ | ✖ | ✖ | ✖ |
| Coordenar, pedir revogação, encerrar incidente (UC-IR-02, 03, 05, 08, 09, 11) | ✖ | ✖ | ✖ | ✖ | ✖ | ✔ | ✖ | ✖ | ✖ |
| Achados, evidências, regressões, controles, `RuleSet` (UC-SA-02 a 07, UC-TX-05) | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✔ | ✖ | ✖ |
| Ler auditoria completa e exportar | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✔ | ✖ |
| Submeter assinatura de checkpoint de auditoria | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ (decisão Q-SEC-5: somente `AUDIT_CUSTODIAN`, B.2a) | ✖ |
| Atribuir papéis, registrar autorização do laboratório (UC-SA-01) | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✔ |
| Ler evidências públicas sanitizadas (UC-SA-08) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |

Uma pessoa pode ter mais de um papel; a separação de funções (B.3) prevalece sobre a soma de papéis.

#### B.2a Papel `AUDIT_CUSTODIAN` (Lote 7, decisão Q-SEC-5)
| Operação | `AUDIT_CUSTODIAN` |
|---|---|
| Submeter assinatura de checkpoint de auditoria | ✔ (única permissão de escrita) |
| Ler o pedido de checkpoint (cabeça da cadeia e exportação necessária para revalidar) | ✔ |
| Qualquer outra operação da matriz B.2 | ✖ |

- `AUDITOR` permanece somente leitura.
- `AUDIT_CUSTODIAN` não pode ser acumulado com `KEY_CUSTODIAN` nem `ADMIN` (SoD-07). A restrição é validada no backend, tanto na atribuição do papel quanto no caso de uso de submissão; a interface não é controle.
- A integridade do checkpoint vem da assinatura com a chave de auditoria (ADR-0012); o papel limita quem pode submeter.

### B.3 Separação de funções
| ID | Regra | Origem |
|---|---|---|
| SoD-01 | Quem prepara um pedido de publicação, alteração de confiança ou rotação não o aprova | ADR-0014, I-TR-13 |
| SoD-02 | Revisão de revogação emergencial é feita por pessoa diferente de quem revogou | ADR-0014, I-TR-20 |
| SoD-03 | `ADMIN` não atribui papéis a si mesmo | Este documento |
| SoD-04 | Atribuição de `ADMIN`, `PUBLISHER` ou `KEY_CUSTODIAN` exige aprovação de um segundo `ADMIN` (proposta Q-SEC-2) | Este documento |
| SoD-05 | O custodiante da chave de auditoria não é custodiante da chave do registro | ADR-0012 (nota), Q-KM-1 |
| SoD-07 | `AUDIT_CUSTODIAN` não é acumulado com `KEY_CUSTODIAN` nem com `ADMIN`; atribuição em conflito é rejeitada no backend (`SOD_CONFLICT`) | ADR-0012 (nota do Lote 7), Q-SEC-5 |
| SoD-06 | Verificação de regressão por pessoa diferente de quem corrigiu é desejável | `security-assurance.md` §10 |
| SoD-IR-01 a SoD-IR-05 | Regras de segregação dos papéis de incidente (SoD-IR-05 acrescentada no Lote 9, Q-IR-7: quem assina o checkpoint de encerramento não é comandante, aprovador de risco nem confirmador de falso alarme) (falso alarme, aceitação de risco, revisão emergencial, checkpoint de encerramento) | `specs/incident-response/design.md` §4.1 (decisões Q-IR-2, Q-IR-3, Q-IR-6) |

### B.4 Dupla aprovação e revogação emergencial
Regras normativas no ADR-0014 e em `specs/trust-verification/design.md` §8 e §9. Este design só acrescenta que a checagem é feita no caso de uso da camada `application`, comparando o `principal_id` do aprovador com o do autor, e não por papel.

### B.5 Proteção de contas administrativas
- MFA (Q-SEC-1) e reautenticação recente (step-up, P-SEC-03) para: aprovar publicação, submeter assinatura, alterar confiança, revogar chave, revogação emergencial, atribuir papel, registrar autorização do laboratório, exportar auditoria.
- Limite de sessões simultâneas por conta (P-SEC-04).
- Limitação de tentativas de login (P-SEC-05).
- Todo login, falha de login, step-up, troca de senha e mudança de papel é auditado.

### B.6 Menor privilégio
- Negação por padrão: toda operação administrativa exige permissão explícita na matriz B.2.
- A autorização é verificada no caso de uso (`application`), recebendo o `Principal` autenticado. Routers também verificam, mas não são a única barreira.
- Esconder rota, botão ou tela na interface não é controle de acesso; testes de autorização chamam a API diretamente (Parte H).
- Respostas de erro de autorização não revelam a existência de recursos fora do escopo do usuário (C.5).
- Sem contas com todos os papéis; `ADMIN` não acumula os demais.

## Parte C — Sessões
Base: ADR-0011 e sua nota de 2026-11-28.

### C.1 Geração e entropia
- Token de sessão opaco com 256 bits de gerador aleatório criptográfico do sistema operacional.
- Token CSRF separado, 256 bits, vinculado à sessão (P-SEC-08).
- Identificadores de recursos expostos (`analysis_id`, `incident_id`, `finding_id`) são UUID aleatórios, sem sequência previsível (DM-06).

### C.2 Armazenamento
- Servidor guarda somente SHA-256 do token (CN-13); o token bruto existe apenas no cookie do navegador.
- Cookie `__Host-verity_admin`, `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, sem `Domain`.
- Nenhum token em `localStorage`, `sessionStorage`, URL ou log.

### C.3 Expiração e revogação
| Evento | Efeito |
|---|---|
| Inatividade P-SEC-01 | Sessão expira |
| Duração absoluta P-SEC-02 | Sessão expira mesmo com uso |
| Logout | Sessão revogada no servidor |
| Troca de senha, desativação de conta, redefinição por `ADMIN` | Todas as sessões da conta revogadas |
| Mudança de papel | Token rotacionado |
| Login | Novo token (prevenção de fixação) |
| Revogação administrativa | Sessão específica ou todas da conta |

Sessões expiradas são removidas após P-SEC-13.

### C.4 CSRF
- Obrigatório em todo método que altera estado nas rotas administrativas (`POST`, `PUT`, `PATCH`, `DELETE`).
- Validação dupla: token sincronizado no cabeçalho e conferência de `Origin` (ou `Referer`) contra a origem configurada.
- Rotas públicas não usam cookie de sessão; por isso não precisam de token CSRF, mas não aceitam cookies administrativos.

### C.5 Proteção contra enumeração
- Login responde sempre "credenciais inválidas", com tempo semelhante para usuário existente e inexistente (cálculo de Argon2id com hash fictício quando o usuário não existe).
- Rotas administrativas: sem sessão, `401`; com sessão sem permissão, `403` uniforme, sem indicar se o recurso existe.
- Verificação pública não lista entradas parecidas (`docs/domain/trust-identity.md` §10).

### C.6 Limitação de tentativas
- Por conta: atraso crescente após P-SEC-05 falhas, sem bloqueio permanente (evita que um atacante bloqueie contas legítimas).
- Por IP: limite de falhas por janela; acima, `429`.
- Contadores em memória da instância única; isso é declarado como limitação (QA-SC-01).

### C.7 Separação entre sessões públicas e administrativas
| Aspecto | Público | Administrativo |
|---|---|---|
| Rotas | `/api/v1/verifications`, `/api/v1/transactions`, `/api/v1/registry`, evidências públicas | `/api/v1/admin/**` |
| Cookie | Nenhum | `__Host-verity_admin` |
| CSRF | Não se aplica | Obrigatório |
| CORS | Origem do Web App | Somente mesma origem |
| Rate limit | Por IP (P-TR-11, P-TX-10, P-TX-11) | Por conta e por IP |
| Interface | Telas públicas | Área administrativa separada, com reautenticação para ações críticas |

## Parte D — Validação e proteção de entradas
Regras gerais: validação de schema na borda (Pydantic, campos desconhecidos rejeitados), limites antes do processamento, normalização por tipo, rejeição em vez de correção silenciosa.

| Entrada | Limite | Normalização e validação | Referência |
|---|---|---|---|
| URL | 2048 caracteres (P-TR-04) | WHATWG URL, IDNA UTS #46, só `https`, sem `userinfo`, comparação por origem | ADR-0010 |
| Texto de mensagem | 10 000 caracteres (P-TR-05), 20 identificadores (P-TR-06) | Extrator determinístico; texto não persistido nem registrado | `specs/trust-verification/design.md` §3.1 |
| Código institucional | 6 a 32 caracteres após normalização (P-TR-07) | NFKC, sem espaços e hífens, maiúsculas, `[A-Z0-9]` | `specs/trust-verification/design.md` §3.2 |
| Endereço de carteira | 20 bytes | EIP-55 obrigatório, com chain ID; sem correção automática | ADR-0010 |
| Calldata | 4096 bytes (P-TX-02); exata para funções suportadas | Hex com `0x`, comprimento par, codificação canônica | `specs/transaction-intelligence/design.md` §4 |
| Quantidades | Inteiro de 0 a 2^256 − 1 em texto | Sem `float` | ADR-0010, P-TX-04 |
| Arquivos (evidências) | P-SEC-10 | Lista de tipos permitidos (texto, JSON, PNG, PDF), conferência de assinatura de bytes, sem arquivos compactados nem SVG, nome do arquivo nunca usado como caminho, armazenamento por hash, download como anexo, varredura de segredos | I-SA-06 |
| Payload JSON | Corpo por rota (P-TX-01 e equivalentes), profundidade e itens P-SEC-09 | UTF-8 válido, chaves duplicadas rejeitadas, sem `NaN`/`Infinity`, inteiros grandes como texto | ADR-0010 |

Proteção contra injeção e abuso:
- **SQL:** acesso somente por ORM ou consultas parametrizadas; nenhuma concatenação de entrada em SQL.
- **HTML e script:** saída sempre escapada pelo frontend; nenhum HTML vindo do usuário é renderizado (T-21); CSP restritiva.
- **Cabeçalhos de segurança:** `Content-Security-Policy` sem scripts inline e com `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Strict-Transport-Security` em `demo-public`.
- **Logs:** logs estruturados; caracteres de controle e quebras de linha escapados (T-40).
- **Comandos e caminhos:** nenhuma execução de shell com entrada do usuário; arquivos acessados só por hash.
- **Templates da Lina:** parâmetros inseridos como texto, nunca interpretados.
- **Requisições de saída:** a aplicação não busca URLs informadas pelo usuário; a única saída de rede é o Anvil na allowlist (sem risco de SSRF por entrada do usuário).

## Parte E — Segredos e criptografia
| Segredo ou chave | Onde fica | Nunca em | Rotação | Revogação e recuperação |
|---|---|---|---|---|
| `APP_SECRET_KEY` (assinatura de valores internos, se usada) | Variável de ambiente por ambiente | Git, logs, frontend | Na troca de ambiente ou suspeita; invalida tokens derivados | Gerar novo valor; sessões encerradas |
| Chave privada do registro | Offline Signer na estação do `KEY_CUSTODIAN`, cifrada | Backend, servidor, containers, Git, frontend, logs (ADR-0013) | P-TR-10 | `key-management.md` §9 e §10 |
| Chave privada de checkpoint de auditoria | Offline Signer na estação do custodiante de auditoria, cifrada, separada da chave do registro (decisão Q-KM-1) | Backend, servidor, Git, frontend, logs | P-SEC-14 | E.2 |
| Chaves públicas e `key_id` | Âncoras, configuração do backend, build do frontend | — | Junto com a privada | Declarações de transição e revogação |
| Hashes de senha | Banco (`shared_principals`) | Logs, exportações públicas | Novo hash a cada troca; parâmetros recalibrados quando necessário | Redefinição por outro `ADMIN` |
| Hashes de token de sessão | Banco (`shared_sessions`) | Logs | A cada login | Revogação imediata |
| Contas do Anvil | Fixture local, valores públicos conhecidos | Qualquer rede não local | — | Nó descartável |
| Credenciais do laboratório | Somente no projeto do laboratório | Projeto da aplicação | Conforme o organizador | Conforme o organizador |

### E.1 Separação entre ambientes
- Cada ambiente (`local-dev`, `test`, `demo-public`) tem segredos e chaves próprios; nenhum valor é reaproveitado entre eles.
- `test` usa chaves efêmeras geradas por execução.
- `demo-public` usa chave de demonstração identificada como tal; o registro é sintético.
- `.env.example` contém só placeholders. A variável `ED25519_PRIVATE_KEY_PATH` não deve ser lida pelo backend (ADR-0013); propõe-se removê-la quando a configuração for implementada (Q-SEC-7). Feito: removida do `.env.example`.

### E.2 Chave de checkpoint de auditoria (decisão Q-KM-1)
- Chave Ed25519 independente da chave do registro, gerada e guardada no Offline Signer de um custodiante de auditoria, que não é o custodiante do registro (SoD-05). No sistema, esse custodiante tem o papel `AUDIT_CUSTODIAN` (Lote 7, B.2a, SoD-07), e o signer roda com perfil de chave de auditoria (ADR-0013, nota do Lote 7).
- O backend nunca a recebe. Ele prepara um pedido de checkpoint (`sequence`, `entry_hash` da cabeça da cadeia, horário) com prefixo `VERITY-AUDIT-CHECKPOINT-v1`; o custodiante revalida a cadeia exportada, assina e submete a assinatura.
- Cadência mínima (P-SEC-15): em cada cerimônia de publicação do registro e no encerramento de cada incidente.
- Entre checkpoints, o backend exporta o hash da cabeça da cadeia após cada evento crítico para um arquivo fora do banco, somente acrescentável. Isso não é assinatura; ajuda a detectar truncamento entre checkpoints.
- Comprometimento da chave de auditoria: revogar, gerar nova chave, registrar o último checkpoint confiável assinado pela chave antiga como ponto de partida e abrir incidente. Checkpoints posteriores ao comprometimento não são considerados confiáveis.
- Limite: alterações feitas depois do último checkpoint verificado podem não ser detectadas (ADR-0012).

### E.3 Backups
- Conteúdo: banco, evidence store e exportação de checkpoints e cabeças da cadeia.
- Proteção: arquivo com permissão restrita e cifrado quando sair da máquina; não contém chaves privadas (que ficam nos Offline Signers).
- Restauração testada antes da demo (QA-AV-05). Depois de restaurar, a cadeia de auditoria é verificada contra o último checkpoint.

## Parte F — Logs e auditoria
### F.1 Eventos obrigatórios de auditoria
| Categoria | Eventos |
|---|---|
| Identidade | Login, falha de login, logout, step-up, troca e redefinição de senha, desativação de conta, atribuição e remoção de papel |
| Trust | Submissão, aprovação, rejeição e expiração de pedido; pedido e submissão de assinatura; publicação; revogação normal e emergencial; revisão emergencial; alteração de confiança; rotação; revogação de chave; rejeição de documento por rollback ou conflito |
| Transaction Intelligence | Publicação de `RuleSet` e de catálogo; bloqueio do simulador por revert não confirmado |
| Security Assurance | Registro de autorização do laboratório; criação e transição de achado; anexo de evidência; mudança de status de controle |
| Incident Response | Todas as entradas da timeline (já append-only) |
| Auditoria | Pedido e submissão de checkpoint; exportação; falha de verificação da cadeia |

Verificações públicas não geram registro individual de auditoria; geram contadores agregados por estado e motivo.

### F.2 Integridade
- Cadeia de hash conforme ADR-0012; checkpoints assinados conforme E.2.
- Somente inserção: a aplicação não expõe atualização nem exclusão; gatilhos no banco bloqueiam `UPDATE` e `DELETE` na tabela de auditoria como defesa adicional. Quem tiver acesso direto ao arquivo ainda pode alterá-lo; por isso a detecção depende dos checkpoints.
- Comando de verificação recalcula a cadeia, confere checkpoints e cabeças exportadas e aponta o primeiro registro divergente.

### F.3 Sanitização e dados pessoais
- Nunca registrar: senhas, tokens, chaves, texto de mensagem verificado, identificador consultado, calldata de usuário em log de aplicação.
- Operadores aparecem por `principal_id` interno; nome de usuário só na tabela de principais.
- IP: não aparece em logs de aplicação. Em auditoria de falha de login, registra-se o IP truncado (proposta: prefixo /24 em IPv4 e /48 em IPv6).
- Teste com valores sentinela confirma ausência desses dados (QA-SEC-07).

### F.4 Retenção (proposta para Q-DM-1)
| Dado | Retenção proposta |
|---|---|
| Logs de aplicação | P-SEC-12 (30 dias) |
| Sessões expiradas | Removidas após P-SEC-13 (7 dias) |
| Auditoria e checkpoints | Durante o projeto, sem exclusão |
| Contadores agregados | Durante o projeto |

### F.5 Acesso e exportação
- Leitura completa e exportação só por `AUDITOR`, com step-up; a exportação é auditada.
- Formato de exportação: registros em linhas JSON com `sequence`, `prev_hash`, `entry_hash`, checkpoints e instruções do comando de verificação.
- Exportações não incluem dados classificados como Secreto (`docs/architecture/data-model.md` §6).

## Parte G — Limites e proteção contra abuso
| Proteção | Valor | Origem |
|---|---|---|
| Rate limit verificação pública | 30/min por IP | P-TR-11 |
| Rate limit análise de transação | 30/min por IP | P-TX-10 |
| Rate limit simulação | 5/min por IP | P-TX-11 |
| Login | P-SEC-05 | Parte C |
| Corpo de requisição | 16 KiB nas rotas públicas; P-SEC-10 para arquivos | P-TX-01, P-SEC-10 |
| Timeout de processamento por requisição | P-SEC-11 | Este documento |
| Timeouts de simulação | 5 s total, 2 s por chamada | P-TX-06, P-TX-07 |
| Enumeração | Erros genéricos, IDs aleatórios, sem listas parecidas | C.5 |

### Comportamento de falha segura
| Situação | Comportamento |
|---|---|
| Qualquer falha na verificação | `UNABLE_TO_CONFIRM`, nunca `RECOGNIZED` (ADR-0009, I-TR-07) |
| Simulação indisponível | `SIMULATION_UNAVAILABLE`, regra `UNDETERMINED` (I-TX-11, I-TX-14) |
| Falha de autorização ou sessão inválida | Negar; nunca permitir por padrão |
| Falha ao gravar auditoria de ação administrativa | A ação inteira é desfeita (mesma transação, ADR-0012, Q-ARCH-5) |
| Rate limiter indisponível | Negar requisição com `503` em vez de liberar sem limite |
| Verificação da cadeia de auditoria falha | Alerta e incidente; a cadeia não é "consertada" automaticamente |

## Parte H — Testes de segurança
| Tipo | O que cobre | Alvo | Estado |
|---|---|---|---|
| Unitários | Normalização, extrator, validação de calldata, regras de risco, política de aprovação, política de sessão, sanitização | Código da VERITY sem rede | planned |
| Integração | Repositórios, auditoria encadeada, verificação de checkpoints, adaptador Anvil, cookies e CSRF pela API | Instância local (`test`) | planned |
| Autorização | Cada rota administrativa × cada papel × sem sessão; SoD-01 a SoD-04; chamada direta à API, sem passar pela interface | Instância local (`test`) | planned |
| Regressão | Um teste permanente por achado `VERIFIED`, com execução antes e depois | Instância local ou laboratório, conforme origem | planned |
| Laboratório da equipe (Juice Shop isolado) | Reprodução e correção de achados `LAB` | Somente o alvo isolado da equipe (`lab/`) | Ativo; ver `lab/README.md` |

Proibido: executar scans, exploração ou testes contra a plataforma do organizador, outros participantes ou terceiros. Ferramentas automatizadas de análise só entram com tarefa aprovada que justifique a dependência.

## Parte I — Status documental (decisão Q-TM-1)
| Status | Significado | Exigência |
|---|---|---|
| `planned` | Especificado e ainda não implementado, ou implementado sem evidência | Estado padrão |
| `partial` | Parte implementada com evidência; o restante continua planejado | Evidência da parte e lista do que falta |
| `implemented` | Implementado e comprovado | Teste na suíte e evidência reproduzível vinculada |
| `not_applicable` | Não se aplica à VERITY | Justificativa registrada |
| `out_of_scope` | Aplicável, mas deliberadamente fora do MVP | Justificativa e risco aceito registrados |
| `pending official lab` | Bloqueado pela indisponibilidade do laboratório oficial | Referência ao ADR-0006 |

Mapeamento do termo anterior: `not_implemented` (usado na seção "Controles e evidências" do threat model) passa a ser `planned` quando há intenção de implementar e `out_of_scope` quando não há. Nenhum controle muda para `implemented` apenas por estar especificado ou ter teste planejado.

## Parâmetros P-SEC
| ID | Parâmetro | Valor inicial | Origem |
|---|---|---|---|
| P-SEC-01 | Expiração por inatividade da sessão administrativa | 15 min | ADR-0011 (proposta confirmada como valor inicial) |
| P-SEC-02 | Expiração absoluta | 8 h | ADR-0011 |
| P-SEC-03 | Janela de reautenticação para ações críticas | 5 min | Proposta |
| P-SEC-04 | Sessões simultâneas por conta | 3 | Proposta |
| P-SEC-05 | Limitação de tentativas de login | Atraso crescente após 5 falhas em 15 min por conta; 20 falhas em 15 min por IP geram `429` | Proposta |
| P-SEC-06 | Comprimento mínimo de senha | 15 caracteres | Proposta |
| P-SEC-07 | Argon2id | 64 MiB, 3 iterações, paralelismo 1, calibrado no hardware alvo | Proposta |
| P-SEC-08 | Token CSRF | 256 bits por sessão | Proposta |
| P-SEC-09 | JSON | Profundidade ≤ 32; listas ≤ 1000 itens | Proposta |
| P-SEC-10 | Arquivo de evidência | ≤ 5 MiB; texto, JSON, PNG, PDF | Proposta |
| P-SEC-11 | Timeout de processamento por requisição | 10 s | Proposta |
| P-SEC-12 | Retenção de logs de aplicação | 30 dias | Proposta (Q-DM-1) |
| P-SEC-13 | Remoção de sessões expiradas | 7 dias | Proposta (Q-DM-1) |
| P-SEC-14 | Rotação planejada da chave de auditoria | 180 dias | Proposta |
| P-SEC-15 | Cadência mínima de checkpoint assinado | Cada cerimônia de publicação e cada encerramento de incidente | Decisão Q-KM-1 |

## Questões abertas
- **Q-SEC-1:** MFA por TOTP obrigatório para `PUBLISHER`, `KEY_CUSTODIAN` e `ADMIN` no MVP.
- **Q-SEC-2:** atribuição de papéis privilegiados com aprovação de segundo `ADMIN` (exige dois administradores na demo).
- **Q-SEC-3:** incluir o hash da cabeça da cadeia de auditoria no payload do registro assinado, ancorando a auditoria publicamente a cada publicação (mudaria o schema v1 de `specs/trust-verification/design.md` §4).
- **Q-SEC-4:** aprovar os valores P-SEC-03 a P-SEC-14.
- **Q-SEC-5 (decidida no Lote 7):** papel `AUDIT_CUSTODIAN` submete as assinaturas de checkpoint; `AUDITOR` continua somente leitura (B.2a, SoD-07, catálogo de papéis em `docs/architecture/context-map.md`).
- **Q-SEC-6:** escala de severidade de achados (A.5).
- **Q-SEC-7:** remover `ED25519_PRIVATE_KEY_PATH` do `.env.example` na implementação. Decidida e feita (`docs/architecture/decision-register.md`).
- **Q-SEC-8:** atualizar `docs/security/key-management.md` §11 para refletir a decisão Q-KM-1 (arquivo fora da lista deste lote).