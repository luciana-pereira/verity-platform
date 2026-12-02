# Security Controls — checklist de evidência

> **Nota normativa (2026-12-02):** Edital nº 01/2026, **Versão 2** (30/11/2026), itens 4.5 e 20.2 e Anexo I - D-10. A equipe é responsável por montar e executar seu próprio laboratório isolado, utilizando aplicação fictícia própria ou aplicação de treinamento open source. Toda massa de teste será sintética. Nenhum sistema real da GLINA, da Plataforma, de outras equipes ou de terceiros poderá ser testado. Onde este documento mencionar "laboratório oficial", `pending official lab` ou "alvo da organização" (texto da Versão 1, que não é mais regra), leia-se o laboratório da equipe (OWASP Juice Shop por digest, em `lab/`); isso não é bloqueio. Ver ADR-0006 e D-D10-1 em `docs/architecture/decision-register.md`.

| Controle | Evidência mínima | Status inicial |
|---|---|---|
| Ed25519 e canonicalização | Vetores de assinatura/verificação | planned |
| Anti-rollback e expiração | Testes de sequência e TTL | planned |
| Revogação | Teste de revogação e cache | planned |
| RBAC no backend | Testes de autorização por papel | planned |
| Sessão segura | Testes de expiração, logout e CSRF conforme modo | planned |
| Rate limiting | Testes por rota/identidade | planned |
| Sanitização de logs | Teste que verifica ausência de segredos | planned |
| Restrição de RPC | Teste que rejeita endpoint/chain não permitidos | planned |
| Isolamento do lab | Inspeção de redes, volumes e credenciais | partial |
| CI de dependências | Relatório de auditoria | planned |

Não mudar `planned` para `implemented` sem evidência anexada ou link de execução reproduzível.

---
## Matriz de controles (Lote 5, planned)
Complementa a tabela acima sem substituí-la. Especificação de cada controle: `specs/security-lab/design.md`. Ameaças: `docs/security/threat-model.md`. Status conforme a decisão Q-TM-1 (seção "Status documental" abaixo).

Tipos de teste: `UNIT` (unitário), `INT` (integração), `AUTHZ` (autorização), `REG` (regressão), `LAB` (laboratório oficial), `REVIEW` (inspeção documentada).

| ID | Controle | Ameaças | Requisitos e decisões | Teste planejado | Evidência necessária | Status |
|---|---|---|---|---|---|---|
| SC-01 | Ed25519 sobre bytes JCS com prefixo de domínio | T-02 | FR-TR-01, ADR-0003, ADR-0010 | UNIT (vetores) | Execução dos vetores com commit | planned |
| SC-02 | Vigência, validade máxima, tolerância de relógio, marca d'água por época | T-03, T-04, T-25 | FR-TR-02, FR-TR-07, FR-TR-12, FR-TR-14, I-TR-19 | UNIT, INT | Testes por passo de `specs/trust-verification/design.md` §6 | planned |
| SC-03 | Revogação e cache limitado | T-04 | FR-TR-12, I-TR-10 | INT | Teste de revogação e expiração de cache | planned |
| SC-04 | Chave do registro fora do backend (Offline Signer) | T-01 | FR-TR-13, ADR-0013 | INT, REVIEW | Inspeção de configuração, imagem e processo; publicação só com assinatura verificada | planned |
| SC-05 | Dupla aprovação e separação de funções | T-10, T-38 | FR-TR-11, ADR-0014, SoD-01 a SoD-04 | AUTHZ | Testes de mesma pessoa e conteúdo alterado | planned |
| SC-06 | Revogação emergencial com revisão posterior | T-27 | ADR-0014, I-TR-20, I-IR-07 | AUTHZ, INT | Teste sem `incident_id`, teste de revisão pendente bloqueando encerramento | planned |
| SC-07 | RBAC no servidor, negação por padrão, checagem no caso de uso | T-10 | FR-IR-03, design B.2, B.6 | AUTHZ | Matriz rota × papel × sem sessão, pela API | planned |
| SC-08 | Autenticação administrativa (Argon2id, MFA proposta, senha mínima) | T-36 | ADR-0011, design B.1, P-SEC-06, P-SEC-07 | UNIT, INT | Testes de hash, login, MFA quando aprovado | planned |
| SC-09 | Sessão opaca com hash, cookie `__Host-`, expiração, rotação e revogação | T-08 | ADR-0011, design C.1 a C.3 | INT | Testes de expiração, logout, rotação no login e na troca de papel | planned |
| SC-10 | CSRF com token sincronizado e conferência de `Origin` | T-09, T-43 | ADR-0011, design C.4 | INT | Requisição sem token e com origem diferente rejeitadas | planned |
| SC-11 | Reautenticação para ações críticas | T-43 | design B.5, P-SEC-03 | AUTHZ | Ação crítica fora da janela rejeitada | planned |
| SC-12 | Validação e normalização de entradas (URL, mensagem, código, carteira, calldata, JSON) | T-05, T-18, T-28, T-42 | ADR-0010, FR-TR-05, FR-TR-08, FR-TX-01, design D | UNIT | Casos válidos e inválidos por tipo | planned |
| SC-13 | Escape de saída e cabeçalhos de segurança | T-21 | design D | INT, REVIEW | Teste de renderização de texto hostil; inspeção dos cabeçalhos | partial |
| SC-14 | Controles de arquivos de evidência | T-41 | I-SA-06, P-SEC-10 | UNIT, INT | Tipos proibidos, assinatura de bytes divergente, tamanho, segredo | planned |
| SC-15 | Rate limiting, limites de payload e timeouts | T-18, T-32 | P-TR-11, P-TX-01, P-TX-10, P-TX-11, P-SEC-05, P-SEC-11 | INT | Testes por rota e identidade | partial |
| SC-16 | Proteção contra enumeração | T-19, T-37 | design C.5 | INT | Respostas e tempos semelhantes para usuário existente e inexistente; `403` uniforme | planned |
| SC-17 | Logs estruturados e sanitizados | T-20, T-40 | QA-SEC-07, design F.3 | INT | Teste com valores sentinela e caracteres de controle | planned |
| SC-18 | Auditoria encadeada com checkpoints assinados por chave offline independente | T-11, T-12, T-39 | ADR-0012, design E.2, F.2 | INT | Alteração e truncamento detectados até o último checkpoint | planned |
| SC-19 | Gestão de segredos e separação de ambientes | T-01, T-24 | design E, E.1 | REVIEW | Varredura de segredos; inspeção de configuração por ambiente | partial |
| SC-20 | Restrição de RPC e isolamento do Anvil | T-16 | ADR-0005, FR-TX-06, P-TX-13 | INT | Endpoint e chain ID não permitidos rejeitados | planned |
| SC-21 | Limites, serialização, snapshot por simulação e conferência do revert | T-15, T-32, T-34 | FR-TX-13, I-TX-11, I-TX-16 | INT | Fila, timeout, gás, estado igual após revert e revert não confirmado | planned |
| SC-22 | Isolamento do laboratório | T-22 | FR-LAB-02, ADR-0006 | REVIEW, LAB | Inspeção de redes, volumes e credenciais | partial (rede `internal` em `lab/compose.yaml`; sem teste automatizado do isolamento) |
| SC-23 | Bloqueio de achados `LAB` sem autorização | T-23 | FR-LAB-01, FR-LAB-04, FR-LAB-05, I-SA-01 | UNIT, AUTHZ | Tentativa de achado `LAB` com laboratório pendente rejeitada | planned |
| SC-24 | Auditoria de dependências e segredos no CI | T-24 | QA-SEC-08 | REVIEW | Relatório do pipeline | partial |
| SC-25 | Outbox para eventos críticos | T-27 | ADR-0015 | INT | Queda simulada entre commit e despacho sem perda; idempotência | planned |
| SC-26 | Sanitização e varredura de segredos em evidências | T-20 | I-SA-06, I-SA-09 | UNIT, INT | Evidência com segredo rejeitada; visão pública só sanitizada | planned |
| SC-27 | Falha segura: nenhum resultado positivo por erro ou ausência de evidência | T-04, T-14, T-35 | ADR-0009, I-TR-07, I-TX-14, FR-TX-11 | UNIT, INT | Cada motivo de falha produz `UNABLE_TO_CONFIRM` ou `UNDETERMINED` | planned |
| SC-28 | Testes de regressão permanentes por achado | — | FR-LAB-03, I-SA-05 | REG | Execução falha antes e aprovada depois, por commit | planned |
| SC-29 | Comunicação de limites: textos de estado sem palavras de fraude ou garantia, versão e horário visíveis, Lina nunca como selo | T-06, T-07, T-33 | ADR-0007, ADR-0009, FR-TR-06, FR-TX-07 | UNIT, REVIEW | Teste dos catálogos de mensagens contra termos proibidos; revisão humana registrada | planned |
| SC-30 | Explicação semântica por catálogo fechado: perfil de contrato, símbolo e `decimals` do catálogo, exibição de `to`, seletor, parâmetros e `value` | T-13, T-17, T-31 | ADR-0016, FR-TX-04, FR-TX-09, I-TX-05 a I-TX-07 | UNIT | Casos de `approve`, `setApprovalForAll` e contrato sem perfil | planned |
| SC-31 | Comparação entre delta de estado, tipo semântico e eventos | T-29 | I-TX-17, R-TX-018, R-TX-019 | INT | Contratos sintéticos divergentes (dependem de Q-TX-4) | planned |
| SC-32 | Âncoras de confiança fixadas no build e distribuídas por canal independente | T-26 | ADR-0003, ADR-0013, `specs/trust-verification/design.md` §5 | REVIEW, INT | Build com chave fixada; documento de chave fora da âncora rejeitado | planned |
| SC-33 | Aviso de que assinaturas fora da cadeia (`permit`, EIP-712) não são analisadas | T-30 | `specs/transaction-intelligence/design.md` §10, Q-TX-6 | REVIEW | Texto presente na tela de análise; a análise dessas assinaturas é `out_of_scope` no MVP | planned |
| SC-34 | Revogação verificável e bloqueio de encerramento | T-44 | FR-IR-08, I-IR-13, I-IR-14, ADR-0015 | INT, AUTHZ | Cada estado do rastreamento; encerramento bloqueado antes de `VERIFIED` | planned |
| SC-35 | Cadeia de custódia, reconferência de hash e retenção de evidências | T-45 | FR-IR-09, I-IR-15, I-IR-16, ADR-0012 | INT | Leitura gera `ACCESSED`; hash divergente bloqueia; evidência permanece após encerramento | planned |
| SC-36 | Sinal com dono, prazo de triagem e decisão justificada | T-46 | FR-IR-07, I-IR-12, P-IR-01 | UNIT, INT | Sinal vencido destacado; `DISMISSED` sem justificativa rejeitado | planned |
| SC-37 | Modelos de comunicação por canal independente sem pedido de credenciais | T-47 | FR-IR-05, I-IR-11, ADR-0007 | UNIT, REVIEW | Teste dos modelos contra termos proibidos; revisão humana registrada | planned |
| SC-38 | Coleta mínima e redação de dados pessoais em evidências | T-48 | FR-IR-06 | REVIEW, INT | Evidência com dados de terceiros sinalizada; original com acesso restrito | planned |
| SC-39 | Critérios de encerramento completos com checkpoint assinado por custodiante que não tomou decisão de encerramento ou de exceção (SoD-IR-05, Lote 9) | T-49 | FR-IR-11, I-IR-17, P-SEC-15, SoD-IR-05 | INT, AUTHZ | Cada critério CL bloqueia; encerramento gera checkpoint por custodiante distinto; checkpoint do comandante, do aprovador de risco ou do confirmador de falso alarme é rejeitado | planned |
| SC-40 | Aceitação excepcional de risco controlada e distinta de revogação confirmada | T-44, T-49 | FR-IR-12, I-IR-18, CN-26, CN-27, CN-29 | AUTHZ, INT | Aceitação incompleta ou por pessoa impedida rejeitada; incidente só encerra como `CLOSED_WITH_ACCEPTED_RISK`; painel e exportação nunca mostram `VERIFIED` | planned |
| SC-41 | Confirmação independente de falso alarme, equipe mínima por cenário e segregação de papéis no incidente | T-49 | FR-IR-13, FR-IR-14, I-IR-19, I-IR-20, SoD-IR-01 a SoD-IR-05 | AUTHZ | Confirmação pelo comandante ou declarante rejeitada; encerramento abaixo do mínimo do cenário (3, 4 ou 5 pessoas, Q-IR-7) bloqueado; atribuição em conflito rejeitada | planned |
| SC-42 | Projeção de incidentes ativos para a via emergencial, com rejeição segura e retentável, monitoramento de atraso e falhas e reconstrução idempotente | T-50 | ADR-0017, I-TR-21, AC-TR-19, CN-30 | INT | Incidente não projetado rejeitado sem efeito; retentativa aceita após o evento; duplicado ignorado; alerta em falha persistente | planned |
| SC-43 | Papel `AUDIT_CUSTODIAN` restrito à submissão de checkpoint e não acumulável com `KEY_CUSTODIAN` ou `ADMIN` | T-52, T-39 | Q-SEC-5, SoD-07, CN-33, ADR-0012 (nota do Lote 7) | AUTHZ | Atribuição em conflito rejeitada pela API; `AUDIT_CUSTODIAN` recebe `403` em qualquer outra operação; `AUDITOR` recebe `403` ao submeter checkpoint | planned |
| SC-44 | Isolamento do Offline Signer e perfis de chave por tipo de documento | T-51, T-01 | ADR-0013 (nota do Lote 7), DR-06, DP-11 | UNIT, REVIEW | Pedido com prefixo fora do perfil recusado; teste de arquitetura confirma que `signer/` não importa `apps/backend`; vetores compartilhados passam nos dois lados | planned |

### Correspondência com a tabela inicial
| Controle da tabela inicial | Controle da matriz |
|---|---|
| Ed25519 e canonicalização | SC-01 |
| Anti-rollback e expiração | SC-02 |
| Revogação | SC-03 |
| RBAC no backend | SC-07 |
| Sessão segura | SC-09, SC-10 |
| Rate limiting | SC-15 |
| Sanitização de logs | SC-17 |
| Restrição de RPC | SC-20 |
| Isolamento do lab | SC-22 |
| CI de dependências | SC-24 |

## Status documental (decisão Q-TM-1)
| Status | Uso |
|---|---|
| `planned` | Especificado e não implementado, ou implementado sem evidência |
| `partial` | Parte implementada com evidência; restante listado |
| `implemented` | Teste na suíte e evidência reproduzível vinculada |
| `not_applicable` | Não se aplica, com justificativa |
| `out_of_scope` | Aplicável, mas deliberadamente fora do MVP, com justificativa e risco aceito |
| `pending official lab` | Descontinuado em 2026-12-02: o laboratório é da equipe (Edital Versão 2, item 4.5; ADR-0006). Não use este status |

O termo `not_implemented` deixa de ser usado: vira `planned` quando há intenção de implementar e `out_of_scope` quando não há. Especificar um controle ou planejar um teste não muda o status.

## Evidências registradas (fase P0, 2026-11-30)
Controles que passaram de `planned` para `partial`. Nenhum é `implemented`: cada um lista o que falta.

| ID | Evidência (teste ou procedimento reproduzível) | O que falta |
|---|---|---|
| SC-13 | `apps/backend/tests/integration/test_http_hardening.py` (cabeçalhos nas respostas JSON, HSTS só em `demo-public`, 429/413/500 com os mesmos cabeçalhos); `apps/backend/tests/integration/test_frontend_static.py` (CSP do frontend) | Teste de renderização de texto hostil no frontend; revisão (REVIEW) dos cabeçalhos num ambiente publicado |
| SC-15 | Rate limit de 30 verificações por minuto por cliente nas duas rotas públicas (`apps/backend/tests/integration/test_http_hardening.py`, `apps/backend/tests/unit/test_rate_limit.py`); limite de corpo de 128 KiB com 413 (mesmo arquivo de integração); timeouts de conexão e de comando do PostgreSQL (`apps/backend/src/verity/shared/infrastructure/db.py`) | Limite por identidade e login (P-SEC-05); limites de transação e simulação (P-TX-*, módulo inexistente); o contador é local ao processo (instância única) |
| SC-19 | `scripts/scan-secrets.py` com 20 testes (`apps/backend/tests/unit/test_scan_secrets.py`); configuração só por variáveis de ambiente; `.dockerignore` em lista de permissão e imagem sem chaves (`scripts/smoke-image.sh`) | Inspeção da configuração por ambiente (REVIEW); gestão de segredos no provedor |
| SC-24 | `.github/workflows/ci.yml` (varredura de segredos na árvore e no histórico, `pip-audit`, `npm audit`), validado com `actionlint`; os mesmos comandos executados localmente | Relatório de uma execução real do pipeline no GitHub, que ainda não ocorreu |
