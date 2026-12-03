# Matriz de conclusão do Desafio 10 (D-10)

**Data da auditoria:** 2026-12-02 (06h24, horário de Brasília). **Branch:** `feat/incident-response`, com 48 entradas locais não commitadas e não enviadas.
**Norma:** Edital nº 01/2026 - Hacklab Glina, **Versão 2, revisada em 30/11/2026** (itens 4.5, 9.2, 9.2-A, 9.4, 9.5, 11.2, 13.5, 18.1 e 20.2; Anexos I e III), mais o guia `10-guia.md` ("Guia"). A Versão 1 e a revisão de 27/11 não são regra.
**Prazos:** meta interna 03/12/2026; limite oficial 04/12/2026 às 23h59 (Brasília), item 9.3. Avaliação pela Banca de 05 a 07/12.

## Como esta matriz foi produzida

- Leitura do código, dos testes, dos documentos e do `git`, com três auditorias paralelas somente de leitura (verificação, transações, laboratório e publicação) e a leitura direta do módulo de Incident Response.
- **Nada foi executado nesta etapa:** nenhum teste, build, lint, migration, deploy nem dispatcher. Por isso **nenhuma linha está `VALIDATED`**. Contagens de testes citadas em documentos (por exemplo, "692 aprovados" no README) são afirmações históricas, sem log versionado.
- **Atualização do mesmo dia:** depois da auditoria foi executada uma rodada parcial de validação, com os resultados exatos em `docs/delivery/validation-run-2026-12-02.md` (backend, PostgreSQL real, signer, frontend, migrations em SQLite; Ruff e mypy com apontamentos). As classificações por linha abaixo refletem a auditoria e **ainda não foram promovidas a `VALIDATED`**: faltam arquivar os logs completos e executar o que consta lá em "Não executado" (laboratório, imagem, `pip-audit`, `npm audit`, histórico de segredos, URL pública).
- O Edital Versão 2 foi lido por inteiro (PDF `Edital_Hacklab_Glina_2026 (1).pdf`, de 02/12; o outro PDF da pasta é a revisão de 27/11 e foi descartado).

## Categorias (uma por linha)

| Categoria | Significado |
|---|---|
| `IMPLEMENTED_PENDING_VALIDATION` | Código identificado; faltam executar e comprovar os testes. |
| `PARTIALLY_IMPLEMENTED` | Implementação incompleta ou integração ausente. |
| `NOT_IMPLEMENTED` | Nenhuma implementação encontrada. |
| `BLOCKED` | Depende de decisão, serviço ou recurso que ainda não existe (interno ou externo). |
| `VALIDATED` | Implementação e testes comprovados por evidência reproduzível. Nenhuma linha, hoje. |
| `PLANNED` | Fora do escopo concluído ou aguardando decisão formal. |

Relação com os status documentais de `docs/security/security-controls.md` (Q-TM-1): `implemented` só vale com a linha `VALIDATED`; `partial` equivale a `PARTIALLY_IMPLEMENTED`; `planned` equivale a `PLANNED` ou `NOT_IMPLEMENTED`.

Prioridade: **P0** risco de desclassificação ou entregável essencial; **P1** funcionalidade técnica essencial e validação; **P2** melhoria, governança ou complemento. Plano: `docs/delivery/d10-plan-until-2026-12-03.md`.

## 1. Riscos que mandam no calendário

| ID | Risco | Fonte | Consequência | Ação |
|---|---|---|---|---|
| R-01 | `deploy/registry/registry.json` vence em **2026-12-02T11:04:53Z** (08h04 em Brasília). Validade máxima de 24 h (P-TR-01); renovação manual com chave offline. | Guia; Edital 9.2-A (a) e (d) | Demo responde `UNABLE_TO_CONFIRM` com `REGISTRY_EXPIRED` durante a avaliação (05 a 07/12) | Q-OPS-1; tarefa T-01 |
| R-02 | `psycopg` e `psycopg-binary` 3.3.9 (LGPL-3.0) vão na imagem publicada. | Edital 9.5 e 13.5 (vedação de copyleft) | Possível violação das regras de licença | Q-LIC-1; tarefa T-02 |
| R-03 | Todo o trabalho recente está em alterações locais; nada confirmado como publicado. | Edital 9.2-A (a) | Avaliador não vê o código nem a demo atual | Tarefas T-04 e T-05 |
| R-04 | Nenhum teste executado e registrado nesta data; achados do laboratório citam scripts fora do repositório (`~/recovery/scripts/`). | Guia ("registre os resultados e a versão do código"); Anexo III (Validação) | Nota baixa em Validação; Relevância e Validação abaixo de 12 não classificam (item 11.2) | Tarefas T-03 e T-06 |
| R-05 | Sem vídeo pitch nem slides. | Edital 9.2 (iii) e 9.2-A (b) | Sem selo "Projeto enviado" e aplica-se o 9.2-A | Tarefa T-07 |
| R-06 | Documentos e regras locais ainda chamavam o laboratório de "oficial pendente". | Edital V2, itens 4.5 e 20.2 | Contradição entre README e `lab/`. **Corrigido nos documentos versionados em 2026-12-02**; restam as regras locais da ferramenta de desenvolvimento (arquivos `00-core` e `50-lab` do steering, locais e não versionados, D-REPO-1). | Tarefa T-22 |

## 2. Verificação ("isto é oficial?")

Fonte do bloco: Edital Anexo I (D-10, entregável 1) e Guia, salvo indicação.

| ID | Requisito | Estado | Arquivo ou componente | Teste necessário | Evidência disponível | Bloqueio | Próxima ação | Prio |
|---|---|---|---|---|---|---|---|---|
| V-01 | Registro assinado Ed25519 sobre JCS, validado em 12 passos | `IMPLEMENTED_PENDING_VALIDATION` | `apps/backend/src/verity/trust/domain/validation.py`; `packages/trust-core/`; `signer/` | `tests/unit/trust/test_validation.py`, `test_schema.py`; `packages/trust-core/tests` (RFC 8785, RFC 8032, Wycheproof) | Testes escritos; nenhuma execução registrada | nenhum | Executar e arquivar a saída (T-03) | P0 |
| V-02 | Versão, validade e revogação; assinatura inválida e registro vencido viram `UNABLE_TO_CONFIRM` | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/policy.py`, `trust/application/registry_state.py`; `scripts/dev.sh --tampered` | `test_policy.py`, `test_registry_state.py`, `tests/integration/test_trust_api.py` | Testes escritos | nenhum | Executar; capturar o caso adulterado (`--tampered`) | P0 |
| V-03 | Três estados exatos e motivos, sem sinônimos | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/reason_codes.py`; `apps/frontend/src/content.ts`, `components/ResultCard.tsx` | `test_policy.py`; `apps/frontend/src/test/content.test.ts`, `App.test.tsx` | Testes escritos | nenhum | Executar | P0 |
| V-04 | Link, domínio, e-mail, telefone de teste, código de referência e mensagem | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/normalization.py`, `extraction.py`; `trust/application/message.py` | `test_normalization.py`, `test_extraction.py`, `test_message.py`, `test_reference_code.py`, `test_trust_2b_api.py` | Testes escritos | nenhum | Executar | P0 |
| V-05 | Carteira (WALLET): Anexo I diz "mensagem, link ou carteira" | `PARTIALLY_IMPLEMENTED` | `normalization.py` devolve `INPUT_TYPE_NOT_SUPPORTED`; `extraction.py` extrai `0x…`; `schema.py` aceita WALLET no registro | Teste de busca de carteira no registro v1 (a escrever) | Hoje: `UNABLE_TO_CONFIRM`, falha segura | Decisão Q-TX-5 (aberta) sobre usar entradas WALLET de Trust | Decidir e implementar o lookup (T-10) | P1 |
| V-06 | Domínio parecido e mistura de alfabetos (`LOOKALIKE_SUSPECTED`, `MIXED_SCRIPT`), sem mudar o estado | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/signals.py`; `trust/infrastructure/unicode_security.py` | `test_signals.py`, `test_unicode_security.py` | Testes escritos | nenhum | Executar | P1 |
| V-07 | Cache não mantém informação desatualizada: TTL 5 min limitado por `expires_at` | `IMPLEMENTED_PENDING_VALIDATION` | `trust/application/registry_state.py`; `shared/config.py` | `test_registry_state.py` | Testes escritos | nenhum | Executar | P1 |
| V-08 | Medir acertos e falsos positivos, separando mensagens legítimas e suspeitas, com exemplos de erro (Guia, "Como testar") | `NOT_IMPLEMENTED` | só descrito em `docs/testing/test-strategy.md` | Corpus sintético (canal reconhecido, desconhecido, parecido, registro vencido, urgência artificial; `.example`) e teste de medição | Nenhuma | Q-MEAS-1 (método e corpus) | Criar corpus e relatório (T-09) | P1 |
| V-09 | Resposta em até 10 s como **objetivo de produto a medir** | `NOT_IMPLEMENTED` | só hipótese de 500 ms em `docs/architecture/quality-attributes.md` (QA-PF-02) | Medição de tempo p50 e p95 na demo real | Nenhuma medição | Q-MEAS-1; depende de V-10 | Medir depois do deploy (T-09); não declarar atingida sem a medição | P1 |
| V-10 | Demo com registro assinado vigente durante a avaliação | `PARTIALLY_IMPLEMENTED` | `deploy/registry/`, `scripts/renew-registry.sh`, `docs/operations/registry-renewal.md` | `GET /api/v1/registry/current` na URL pública; workflow `registry-monitor.yml` | GET funcional de 2026-12-03 16:08Z: **503 `REGISTRY_EXPIRED`**. O monitor local (16:04Z) confirma sequência 2 com assinatura válida e encadeada com a 1, vencida em 2026-12-03 10:23:46Z | Renovação manual pela custodiante (validade máxima de 24 h) | Renovar, publicar por PR com o check verde e repetir perto da banca | P0 |
| V-11 | Verificador abre no navegador sem login, mostra versão e validade da lista e o aviso de que reconhecido não prova segurança | `IMPLEMENTED_PENDING_VALIDATION` | `apps/frontend/src/App.tsx`, `components/ResultCard.tsx`; `tests/integration/test_frontend_static.py` | `App.test.tsx`, `test_frontend_static.py`; teste manual em aba anônima | Testes escritos | Deploy (S-02) | Executar e conferir em aba anônima | P0 |
| V-12 | Análise heurística de phishing em mensagens (urgência, pedido de senha ou código, cobrança, prêmio, links ofuscados, domínio parecido com marca), correlacionada com o registro e sem novo estado | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/phishing.py`, `phishing_brands.py`, `phishing_model.py`; `trust/application/message.py`; `apps/frontend/src/components/PhishingAnalysisPanel.tsx`; `docs/domain/phishing-heuristics.md`; ADR-0023 | `tests/unit/trust/test_phishing.py`, `tests/integration/test_phishing_api.py`, `apps/frontend/src/test/phishing_analysis.test.tsx` | Testes escritos e executados localmente em 2026-12-03 (69 backend, 31 frontend nos arquivos tocados) | Sem corpus rotulado: falsos positivos e negativos não medidos (V-08); lista de marcas pequena; só português | Montar o corpus de V-08 com mensagens legítimas e suspeitas sintéticas e medir; conferir domínios da lista de marcas | P1 |
| V-13 | Monitor do registro: assinatura, validade, sequência, encadeamento, publicado igual ao repositório e alerta antes do vencimento (margem configurável, padrão 6 h), sem chave privada | `IMPLEMENTED_PENDING_VALIDATION` | `scripts/check-registry.py`, `.github/workflows/registry-monitor.yml` (agendado de hora em hora, manual, PR e push em `deploy/registry/**`); `docs/operations/registry-renewal.md` | `tests/unit/test_check_registry.py` | 31 testes locais aprovados em 2026-12-03; execução local contra PRD (`EXPIRED`, publicado 503); `actionlint` sem erro | Nunca executado no GitHub Actions; o agendamento só roda a partir de `master` | Mesclar em `master`, disparar manualmente e anexar o artifact `registry-check` | P0 |
| V-14 | Indicador do registro com estado real e discreto quando vigente; vencido, recusado, ainda não vigente, indisponível e sem conexão diferenciados; código técnico só em "Detalhes técnicos"; aviso de que não constar do registro não é fraude | `IMPLEMENTED_PENDING_VALIDATION` | `apps/frontend/src/registryStatus.ts`, `components/RegistryChip.tsx`, `pages/RegistryPage.tsx`, `pages/HomePage.tsx` | `src/test/registry_status.test.tsx`, `App.test.tsx` | Testes locais aprovados em 2026-12-03 (jsdom; sem conferência visual em navegador) | Deploy | Conferir na URL pública depois da renovação | P1 |

## 3. Decodificador de transações

Fonte do bloco: Edital Anexo I (entregável 2) e Guia ("contrato, função, parâmetros, permissões antes/depois e explicação esperada").

| ID | Requisito | Estado | Arquivo ou componente | Teste necessário | Evidência disponível | Bloqueio | Próxima ação | Prio |
|---|---|---|---|---|---|---|---|---|
| X-01 | Decodificação estática (catálogo v1, seletores Keccak-256, EIP-55) | `IMPLEMENTED_PENDING_VALIDATION` | `transaction_intelligence/domain/catalog.py`, `decoding.py`, `validation.py`; `infrastructure/keccak.py` | `tests/unit/transaction_intelligence/` | Testes escritos | nenhum | Executar | P0 |
| X-02 | Contrato, função e parâmetros exibidos | `IMPLEMENTED_PENDING_VALIDATION` | `apps/frontend/src/features/transaction-intelligence/` | `transaction.test.tsx`, `test_transactions_api.py` | Testes escritos | nenhum | Executar | P0 |
| X-03 | Autorização de gasto excessiva (R-TX-001, limite 2^255) | `IMPLEMENTED_PENDING_VALIDATION` | `transaction_intelligence/domain/rules.py` | `test_the_unlimited_threshold_is_2_pow_255` e correlatos | Testes escritos | nenhum | Executar | P0 |
| X-04 | Endereço ou contrato **não reconhecido** (R-TX-005 a 007) | `BLOCKED` | `rules.py` (sempre `NOT_EVALUATED`, `WALLET_RECOGNITION_NOT_AVAILABLE`) | Teste com carteira no registro de Trust | Só o teste de `NOT_EVALUATED` | Q-TX-5 (aberta) e V-05 | Decidir e implementar com V-05 (T-10) | P1 |
| X-05 | Resumo em português | `PARTIALLY_IMPLEMENTED` | textos por código em `features/transaction-intelligence/content.ts` e `lina.ts`; backend só devolve códigos | Teste de que todo `reason_code` tem texto | Testes de frontend escritos | Nenhum | Aceitar os textos no frontend e documentar, ou espelhar no backend (T-18) | P2 |
| X-06 | Classificação de risco determinística, sem nível "seguro" | `IMPLEMENTED_PENDING_VALIDATION` | `rules.py` | `test_no_level_or_summary_ever_says_safe` | Testes escritos | nenhum | Executar | P0 |
| X-07 | Simulação em Anvil (chain ID 31337, contratos sintéticos) | `NOT_IMPLEMENTED` | não há `EvmNodePort`, cliente JSON-RPC, `contracts/` nem Anvil no `lab/compose.yaml` | Teste de integração com Anvil local | Nenhuma | ADR-0005 limita a ambiente local; tempo | Só se sobrar tempo (T-17); senão manter a limitação documentada | P2 |
| X-08 | `SIMULATION_UNAVAILABLE` quando não há simulação executável | `IMPLEMENTED_PENDING_VALIDATION` | `analysis.py`, `rules.py` (R-TX-020) | `test_a_simulation_request_is_unavailable...`, `test_public_demo_never_simulates` | Testes escritos | nenhum | Executar | P0 |
| X-09 | Estado antes e depois (permissões) | `NOT_IMPLEMENTED` | depende de X-07 | Teste com delta de estado | Nenhuma | X-07 | Documentar a limitação; considerar exemplo estático com ressalva (T-11) | P1 |
| X-10 | Casos fictícios completos (contrato, função, parâmetros, antes/depois, explicação esperada), incluindo contrato não reconhecido | `PARTIALLY_IMPLEMENTED` | 5 exemplos em `content.ts` (aprovação máxima, transferência, operador, valor nativo, função desconhecida) | Fixtures com saída esperada | 5 exemplos, sem antes/depois nem contrato não reconhecido | X-04, X-09 | Criar fixtures e casos (T-11) | P1 |
| X-11 | Valores sem `float`; inteiros como texto decimal | `IMPLEMENTED_PENDING_VALIDATION` | `transaction_intelligence/` | `test_the_domain_never_uses_float` | Testes escritos | nenhum | Executar | P1 |
| X-12 | Rate limit e validação de entrada da API | `IMPLEMENTED_PENDING_VALIDATION` | `main.py`, `transaction_intelligence/presentation/api.py` | `test_transactions_api.py` | Testes escritos | nenhum | Executar | P0 |
| X-13 | Rede, contrato, origem e destino, valor com unidade, movimentações e permissões concedidas, calculados no backend | `IMPLEMENTED_PENDING_VALIDATION` | `transaction_intelligence/domain/effects.py`, `units.py`, `networks.py`; `presentation/api.py` (`network`, `contract`, `permissions`, `movements`, `value_display`); `features/transaction-intelligence/` | `tests/unit/transaction_intelligence/test_effects_and_units.py`, `test_transactions_api.py`, `apps/frontend/src/test/transaction_effects.test.tsx` | Testes executados localmente em 2026-12-03 (149 backend no módulo, 34 frontend nos arquivos tocados) | Sem `ContractProfile`, o significado de `transfer`, `approve` e `transferFrom` não é confirmado e a quantidade de token fica em unidade mínima (ADR-0016) | Registrar perfis sintéticos quando houver contratos no Anvil (Q-TX-4) | P0 |
| X-14 | Redes Ethereum (1), Polygon PoS (137), BNB Smart Chain (56), Arbitrum One (42161) e Base (8453), leitura on-chain (código do destino, receipt e eventos) | `BLOCKED` | só Anvil 31337 em `domain/networks.py`; não há cliente RPC | Testes com RPC simulado (chainId divergente, timeout, receipt indisponível) | Nenhuma | ADR-0005 (emenda D-D3: restrito ao Anvil enquanto os adaptadores do ADR-0020 não existem), ADR-0020 `Proposed`, Q-EVM-1 (provedores de RPC) aberta, regra de workspace `40-evm` (rejeita outros chain IDs) | Decidir Q-EVM-1, aceitar o ADR-0020 e atualizar as regras `00-core` e `40-evm`; depois, adaptador por rede com allowlist, timeout, retry único e circuit breaker | P0 |

## 4. Laboratório e defesas de base

Fonte do bloco: Edital 4.5, 20.2 e Anexo I (entregáveis 3 a 5), Guia.

| ID | Requisito | Estado | Arquivo ou componente | Teste necessário | Evidência disponível | Bloqueio | Próxima ação | Prio |
|---|---|---|---|---|---|---|---|---|
| L-01 | Aplicação e versão escolhidas: OWASP Juice Shop v19.0.0, imagem por digest | `IMPLEMENTED_PENDING_VALIDATION` | `lab/compose.yaml`, `lab/Dockerfile`, `lab/README.md` | Subir o laboratório e confirmar o digest | Documentado; digest no compose | nenhum | Conferir ao reproduzir (T-06) | P0 |
| L-02 | Isolamento: rede `internal`, sem porta publicada, sem volume nem segredo da VERITY | `IMPLEMENTED_PENDING_VALIDATION` | `lab/compose.yaml`; passo de conferência em `security-lab.yml` | `docker network inspect` e `docker port` antes dos testes | Execução local em 2026-12-03: `internal=true`, nenhuma porta publicada (`isolation.txt`) | Execução no GitHub Actions | Rodar o workflow e anexar o artifact | P0 |
| L-03 | Guarda que recusa alvo que não seja o laboratório | `IMPLEMENTED_PENDING_VALIDATION` | `lab/tests/conftest.py` (`ALLOWED_HOSTS`), `lab/tests/test_lab_guard.py` | Teste da própria guarda, sem rede | 8 casos aprovados localmente em 2026-12-03 (inclui a URL publicada da VERITY como alvo recusado) | Execução no GitHub Actions | Rodar o workflow | P1 |
| L-04 | Massa de teste criada pela equipe (contas fictícias, credenciais descartáveis) | `PARTIALLY_IMPLEMENTED` | usa os dados de demonstração do Juice Shop (`NODE_ENV: ci`) | Script que cria contas sintéticas na cópia | Nenhuma conta criada pela equipe | nenhum | Criar o seed sintético (T-12) | P1 |
| L-05 | LAB-001 (SQL injection no login): reprodução na cópia isolada | `IMPLEMENTED_PENDING_VALIDATION` | `lab/findings/LAB-001.md`, `lab/tests/test_lab_001_sql_injection_login.py` | Rodar `lab-tests` | Achado cita "2 de 2 PASSED" sem log versionado | nenhum | Reproduzir e arquivar o log (T-06) | P0 |
| L-06 | LAB-002 (XSS persistente em feedback) | `IMPLEMENTED_PENDING_VALIDATION` | `lab/findings/LAB-002.md`, `lab/tests/test_lab_002_persisted_xss_feedback.py` | Rodar `lab-tests` | Achado cita resultados sem log versionado | nenhum | Reproduzir e arquivar o log (T-06) | P0 |
| L-07 | Evidência antes e depois **reproduzível a partir do repositório** | `NOT_IMPLEMENTED` | os scripts estão em `~/recovery/scripts/` (fora do repositório) | Script versionado que reproduz o "falha antes, passa depois" | Nenhuma versionada | nenhum | Trazer os scripts para o repositório e arquivar o resultado (T-06) | P0 |
| L-08 | Correções com testes automatizados | `PARTIALLY_IMPLEMENTED` | `apps/backend/tests/integration/test_sql_injection_regression.py`; `apps/frontend/src/test/xss_regression.test.tsx` | Executar; avaliar se mostram correção ou só defesa pré-existente | Os achados dizem que não houve mudança de código; os testes provam defesas que já existiam | nenhum | Apresentar com honestidade; acrescentar achados SELF com correção real (T-12, T-14) | P1 |
| L-09 | Matriz de ameaças do Guia: outro perfil, entrada não validada, sessão expirada, segredo no código de treino | `NOT_IMPLEMENTED` | existem só 2 achados | Um achado e um teste por tema | Nenhuma | nenhum | Acrescentar achados (T-12) | P1 |
| L-10 | Limite de requisições | `IMPLEMENTED_PENDING_VALIDATION` | `shared/infrastructure/rate_limit.py`, `http_security.py`, `main.py` | `tests/unit/test_rate_limit.py`, `test_rate_limit_rules.py`, `test_http_hardening.py` | Testes escritos; em memória, instância única | nenhum | Executar; `D-HTTP-2` não foi conferido na URL real | P0 |
| L-11 | Validação de entrada | `IMPLEMENTED_PENDING_VALIDATION` | Pydantic com `extra="forbid"` e limites; corpo máximo 128 KiB | testes das APIs; `test_sql_injection_regression.py` | Testes escritos | nenhum | Executar | P0 |
| L-12 | Segredos fora do código | `IMPLEMENTED_PENDING_VALIDATION` | `.env.example`, `scripts/scan-secrets.py`, job `secrets` do CI, `render.yaml` (`sync: false`) | `tests/unit/test_scan_secrets.py`; executar o scanner na árvore e no histórico | O CI nunca rodou no GitHub | nenhum | Executar o scanner (T-03) | P0 |
| L-13 | Logs seguros (sem senha, token nem documento) | `IMPLEMENTED_PENDING_VALIDATION` | `shared/infrastructure/logging.py` | `tests/unit/test_logging.py` | Testes escritos | nenhum | Executar | P1 |
| L-14 | Teste de sobrecarga controlado | `NOT_IMPLEMENTED` | não há script de carga | Carga leve e limitada contra a instância local ou o laboratório | Só testes unitários do limitador | nenhum | Escrever e executar o teste controlado (T-13) | P1 |
| L-15 | Sessão e permissões (testar no laboratório) | `NOT_IMPLEMENTED` | a VERITY não tem autenticação (ADR-0011 `PLANNED`) | Teste de sessão expirada e acesso entre perfis no Juice Shop | Nenhuma | Q-SEC-1..4 e ADR-0011 para a VERITY | Cobrir só no laboratório (T-12); VERITY segue `PLANNED` | P2 |
| L-16 | Referência ao OWASP ASVS sem declarar certificação | `IMPLEMENTED_PENDING_VALIDATION` | `lab/findings/`, `docs/security/` | Revisão textual | Textos dizem "catálogo de referência" | nenhum | Manter | P1 |
| L-17 | Laboratório no CI, separado da aplicação publicada | `IMPLEMENTED_PENDING_VALIDATION` | `.github/workflows/security-lab.yml` (jobs `lab`, `regression`, `report`), `lab/report.py`; matriz em `docs/security/d10-lab-test-matrix.md` | Execução do workflow com artifacts `d10-lab-evidence`, `d10-regression-evidence` e `d10-security-report` | Passos reproduzidos localmente em 2026-12-03: 194 casos, 194 aprovados; `actionlint` 1.7.7 sem erro | Nunca executado no GitHub Actions | Disparar `workflow_dispatch` e guardar o relatório | P0 |
| L-18 | Laboratório fora do produto publicado (sem tela, rota, menu nem arquivos na imagem) | `IMPLEMENTED_PENDING_VALIDATION` | frontend sem `features/security-assurance`; `main.py` só monta `/api/v1/security-assurance/findings` com `SECURITY_FINDINGS_PATH`, proibido em `demo-public`; `Dockerfile` sem `lab/`; `scripts/smoke-image.sh` confere 404 e ausência de `/app/lab` | `test_security_assurance_api.py`, `layout.test.tsx` | Testes locais aprovados em 2026-12-03. **PRD ainda expõe a rota** (GET de 2026-12-03 15:18Z respondeu 200), porque a mudança não foi publicada | Deploy | Publicar e conferir 404 na URL pública | P0 |

## 5. Incident Response e integração com Trust

Fonte do bloco: Edital Anexo I (D-10 cita o time que precisa conter o incidente), Guia ("roteiro de 30 minutos", "revogação do registro afetado"), ADR-0015, ADR-0017, ADR-0019 (`Proposed`), `specs/incident-response/`.

| ID | Requisito | Estado | Arquivo ou componente | Teste necessário | Evidência disponível | Bloqueio | Próxima ação | Prio |
|---|---|---|---|---|---|---|---|---|
| I-01 | Ciclo de vida e timeline somente inserção | `IMPLEMENTED_PENDING_VALIDATION` | `incident_response/domain`, `infrastructure/repository.py`, migration `0003` | `tests/unit/incident_response/`, `test_incident_response_repository.py` | Testes escritos | nenhum | Executar em SQLite e PostgreSQL (T-03) | P1 |
| I-02 | `CLOSED` terminal (domínio, repositório, banco, API) | `IMPLEMENTED_PENDING_VALIDATION` | `domain/model.py`; migration `0004` | `test_domain.py`, `test_incident_response_repository.py`, `test_incident_response_api.py` | Testes escritos | Aprovação do ADR-0019 | Executar; aprovar o ADR | P1 |
| I-03 | `aggregate_version` distinta de `event_version` | `IMPLEMENTED_PENDING_VALIDATION` | `repository.py`; `specs/incident-response/integration-events.md` | testes do repositório e `test_incident_projection.py` | Testes escritos | Aprovação formal do ADR-0019 (`Proposed`) | Executar; aprovar | P1 |
| I-04 | Outbox sem perda silenciosa (handler ausente é falha; escopo exige handlers) | `IMPLEMENTED_PENDING_VALIDATION` | `shared/infrastructure/outbox.py`, `outbox_runner.py`, `main.py` | `tests/integration/test_outbox.py`, `test_outbox_wiring.py` | Testes escritos | nenhum | Executar | P1 |
| I-05 | Consumidor idempotente e atômico (`process_once`, `shared_processed_events`) | `IMPLEMENTED_PENDING_VALIDATION` | `trust/infrastructure/incident_events.py` | `test_trust_incident_projection.py` | Testes escritos | nenhum | Executar em SQLite e PostgreSQL | P1 |
| I-06 | `trust_active_incidents`, regra de versão, lápide e reconstrução | `IMPLEMENTED_PENDING_VALIDATION` | `trust/domain/incident_projection.py`; migration `0005` | `test_incident_projection.py`, `test_trust_incident_projection.py`, `test_migrations.py` | Testes escritos; migrations **não aplicadas** | nenhum | Aplicar em banco de teste e executar | P1 |
| I-07 | Despachante da outbox em processo | `IMPLEMENTED_PENDING_VALIDATION` | `OUTBOX_DISPATCHER_ENABLED`, desligado por padrão | `test_outbox_wiring.py` | Testes escritos | Ligar só após a validação | Ligar localmente depois de validar; não em produção | P2 |
| I-08 | Consulta "incidente ativo?" e `INCIDENT_NOT_ACTIVE_OR_NOT_PROJECTED` | `NOT_IMPLEMENTED` | não há `RevocationCommands` em Trust | Teste de rejeição segura | Nenhuma | I-09 | Fora de 03/12 | P2 |
| I-09 | Revogação integrada (RevocationCommands, publicação, aprovação dupla, revisão emergencial) | `BLOCKED` | Trust não tem publicação nem revogação | testes de AC-TR-14 e AC-TR-19 | Nenhuma | **Q-SEC-1..4, P-TR-09, Q-TR-4/5**; ADR-0011 (autenticação) | Manter `PLANNED`; não declarar concluída | P2 |
| I-10 | Roteiro de 30 minutos (responsável, canal de aviso, preservação de evidência, revogação, orientação ao investidor), sem enviar mensagens reais | `PARTIALLY_IMPLEMENTED` | só o desenho em `specs/incident-response/design.md` §5; sem roteiro utilizável nem tela | Revisão do roteiro; exercício simulado com dados sintéticos | Desenho | A meta de 30 min é objetivo, não resultado | Escrever o roteiro como documento (T-16) | P1 |
| I-11 | Evidências com custódia e hash | `NOT_IMPLEMENTED` | — | testes de custódia | Nenhuma | Identidade e papéis | Fora de 03/12 | P2 |
| I-12 | SoD, quórum (3, 4, 5 pessoas) e `AUDIT_CUSTODIAN` | `BLOCKED` | só documentado em `specs/incident-response/sod-and-quorum.md` | testes de SoD | Nenhuma | ADR-0011; Q-SEC-1..4; `shared_role_grants` inexistente | Manter `PLANNED` | P2 |
| I-13 | Checkpoint de auditoria assinado | `BLOCKED` | `shared_audit_checkpoints.signature` sempre nulo | verificação de checkpoint | Nenhuma | Offline Signer sem perfil de auditoria; `AUDIT_CUSTODIAN` | Manter `PLANNED` | P2 |
| I-14 | API administrativa `/api/v1/admin/incidents` | `PARTIALLY_IMPLEMENTED` | `incident_response/presentation/api.py`; `INCIDENT_ADMIN_API_ENABLED` | `test_incident_response_api.py` | Testes escritos; **sem autenticação** | ADR-0011 | Proteção real fora de 03/12; manter desligada e recusada em `demo-public` | P2 |
| I-15 | Tela de incidentes | `IMPLEMENTED_PENDING_VALIDATION` | `apps/frontend/src/features/incident-response/` | `incident_response.test.tsx` | Testes escritos | API desligada em produção | Executar; mostrar em ambiente local | P2 |
| I-16 | Testes em PostgreSQL | `IMPLEMENTED_PENDING_VALIDATION` | `tests/integration/test_postgres.py`; serviço `postgres:17-alpine` no CI | `VERITY_TEST_POSTGRES_URL` | Testes escritos | Servidor PostgreSQL descartável | Executar (T-03) | P1 |

## 6. Publicação e submissão

| ID | Requisito | Fonte | Estado | Arquivo ou componente | Teste necessário | Evidência disponível | Bloqueio | Próxima ação | Prio |
|---|---|---|---|---|---|---|---|---|---|
| S-01 | Repositório público | Edital 9.2-A (a) | `PARTIALLY_IMPLEMENTED` | remoto `origin` em `github.com/luciana-pereira/verity-platform`; trabalho atual não commitado | Abrir em aba anônima | Remoto existe; visibilidade não verificada | Decisão de commit, push e merge | T-04 | P0 |
| S-02 | Demo pública no navegador | 9.2 (v), 9.2-A (a) | `PARTIALLY_IMPLEMENTED` | `Dockerfile`, `render.yaml`, `apps/frontend/vercel.json` (reescreve `/api` para `verity-vxp8.onrender.com`) | Smoke test e aba anônima | Arquivos existem; publicação não conferida | Deploy | T-05 | P0 |
| S-03 | Sem baixar, sem cadastro, sem login | 9.2-A (d) | `IMPLEMENTED_PENDING_VALIDATION` | rotas públicas de verificação e transação; API administrativa desligada | Aba anônima | Código sem autenticação nessas rotas | S-02 | Conferir na URL | P0 |
| S-04 | Frontend e backend integrados | 9.2 | `IMPLEMENTED_PENDING_VALIDATION` | `FRONTEND_DIST_PATH`, `test_frontend_static.py` | `npm run build` + `test_frontend_static.py` | Testes escritos | nenhum | Executar | P0 |
| S-05 | Banco persistente | ADR-0018 | `PARTIALLY_IMPLEMENTED` | PostgreSQL (Neon) por `DATABASE_URL`; migrations no `entrypoint.sh` | Smoke com PostgreSQL | Configuração e testes escritos; Neon não conferido | Deploy; Q-LIC-1 (driver) | T-05 | P0 |
| S-06 | Testes após o deploy | Guia | `PARTIALLY_IMPLEMENTED` | `scripts/smoke-image.sh`, `docs/delivery/deploy-render.md` | Executar contra a URL | Scripts existem; nunca executados contra a URL real | S-02 | T-05 | P0 |
| S-07 | Vídeo pitch de até 3 minutos **ou** slides | 9.2 (iii), 9.2-A (b) | `NOT_IMPLEMENTED` | — | Link público aberto em aba anônima | Nenhuma | Roteiro, gravação ou slides | T-07 | P0 |
| S-08 | Declaração de uso de IA | 9.2 (vii) | `IMPLEMENTED_PENDING_VALIDATION` | `README.md`, "Uso de IA no desenvolvimento" | Revisão final | Texto existe | Reler após as mudanças | T-08 | P0 |
| S-09 | Declaração de originalidade e licenças de terceiros | 9.4, 9.5, 13.5 | `PARTIALLY_IMPLEMENTED` | `THIRD_PARTY_NOTICES.md`, `LICENSE` (MIT) | Comparar `uv.lock` e `package-lock.json` com a lista | Lista existe, não comparada ao lock; imagem base `python:3.12-slim` não listada | Q-LIC-1; termos da mascote Lina | T-02, T-08 | P0 |
| S-10 | Todos os links públicos, em aba anônima, até o resultado | 9.2-A (c) | `NOT_IMPLEMENTED` | — | Aba anônima | Nenhuma | Conferir no fim | T-07 | P0 |
| S-11 | Conduta: sem linguagem ofensiva em texto, código, vídeo e demo | 9.2-A (e) | `PLANNED` | — | Busca e revisão | Nenhuma verificação feita | Revisar antes de enviar | T-08 | P0 |
| S-12 | Campos do item 9.2 preenchidos e selo "Projeto enviado" | 9.2, 9.2-A (f) | `NOT_IMPLEMENTED` | página do projeto na Plataforma | Conferir o selo | Nenhuma | Preencher na Plataforma | T-07 | P0 |
| S-13 | Documentação técnica na página do projeto (o que faz, como testar, tecnologias, testes, limitações, dados fictícios, componentes e licenças) | 9.2 (vi) | `PARTIALLY_IMPLEMENTED` | `README.md` | Revisão | README existe, mas diz que a publicação "ainda não foi feita" | Estado real do deploy | T-08 | P0 |
| S-14 | CI no GitHub | Boa prática | `IMPLEMENTED_PENDING_VALIDATION` | `.github/workflows/ci.yml` | Executar após o push | Nunca rodou | S-01 | T-04 | P1 |
| S-15 | Pontuação extra (check-in na live de 27/11) | 8.3, Anexo III | `PLANNED` | — | Conferir na Plataforma | Não depende do projeto | Conferir se algum integrante fez o check-in | — | P2 |

## 7. Pendências formais que continuam abertas

Identificadas aqui para não serem apresentadas como concluídas. Nenhuma bloqueia as funcionalidades independentes (verificador, decodificador, laboratório, defesas de base).

| Pendência | Onde | Efeito |
|---|---|---|
| `Q-SEC-1` a `Q-SEC-4` (MFA, segundo `ADMIN`, ancoragem da auditoria, parâmetros P-SEC-03 a P-SEC-14) | `docs/architecture/decision-register.md` | Bloqueiam autenticação, step-up, SoD e checkpoint (I-09, I-12, I-13) |
| `P-TR-09` (prazo da revisão emergencial) | `specs/trust-verification/design.md` | Bloqueia a revisão emergencial e CL-04 |
| `Q-TR-4` e `Q-TR-5` (renovação sem mudança de conteúdo; parâmetros P-TR-05 a 11) | idem | Bloqueiam a publicação com aprovação dupla |
| `Q-TX-5` (reconhecer contratos via WALLET de Trust) | `specs/transaction-intelligence/design.md` | Bloqueia X-04 e V-05 |
| `Q-LIC-1`, `Q-OPS-1`, `Q-MEAS-1` | `docs/architecture/decision-register.md` | Novas nesta data (R-02, R-01, V-08 e V-09) |
| Aprovação do ADR-0019 | `docs/architecture/decisions/` | `aggregate_version` e `CLOSED` terminal seguem `Proposed` |
| ADR-0011 (autenticação) | `docs/architecture/decisions/` | Sem ele, nenhum fluxo administrativo é protegido |

## 8. Visões consolidadas

**Bloqueios reais (`BLOCKED`):** X-04 (Q-TX-5), I-09 (Q-SEC-1..4, P-TR-09, Q-TR-4/5, ADR-0011), I-12 e I-13 (ADR-0011, `AUDIT_CUSTODIAN`, perfil de auditoria do signer). Não há bloqueio por laboratório da organização.

**Implementadas, só falta validar (`IMPLEMENTED_PENDING_VALIDATION`):** V-01 a V-04, V-06, V-07, V-11; X-01 a X-03, X-06, X-08, X-11, X-12; L-01 a L-03, L-05, L-06, L-10 a L-13, L-16; I-01 a I-07, I-15, I-16; S-03, S-04, S-08, S-14. A primeira rodada de validação (T-03) converte a maior parte delas em `VALIDATED`, se passarem.

**Parciais (`PARTIALLY_IMPLEMENTED`):** V-05, V-10, X-05, X-10, L-04, L-08, I-10, I-14, S-01, S-02, S-05, S-06, S-09, S-13.

**Ausentes (`NOT_IMPLEMENTED`) que exigem desenvolvimento ou produção de conteúdo:** V-08 e V-09 (corpus e medição), X-07 e X-09 (Anvil e antes/depois), L-07 (evidência reproduzível no repositório), L-09 (matriz de ameaças), L-14 (carga), L-15, L-17, I-08, I-11, S-07, S-10, S-12.

**Decisões internas pendentes:** Q-LIC-1, Q-OPS-1, Q-MEAS-1, Q-TX-5, aprovação do ADR-0019, política de commit, push e merge, e os itens da seção 7.

**Dependências externas:** a Plataforma (`hacklabglina.com/times`) para a submissão; Render, Neon e Vercel para a demo; GitHub para o repositório público; a custodiante e a chave offline para o registro assinado; Docker para o laboratório.
