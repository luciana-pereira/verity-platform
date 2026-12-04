# Matriz de conclusão do Desafio 10 (D-10)

- **Revisão:** 2026-12-03, com as consultas de leitura de 2026-12-04 00:54 UTC (21h54 de 03/12 em Brasília).
- **Código de referência:** `master` em `8531344` (merge do PR #41), que contém `18b1f4e` (registro sequência 3). O código da aplicação é o mesmo de `bc498da`; `18b1f4e` só altera `deploy/registry/registry.json`.
- **Norma:** Edital nº 01/2026 - Hacklab Glina, Versão 2 (30/11/2026), Anexo I (D-10), itens 4.5, 9.2, 9.2-A, 9.5, 13.5 e 20.2, mais os esclarecimentos da organização de 03/12/2026 (seção 2).
- **Prazo:** 04/12/2026 às 23h59 (Brasília). Avaliação pela Banca de 05 a 07/12.
- **Nesta revisão nada foi reexecutado.** Os resultados vêm da auditoria de 2026-12-03 (seção 3). A substituição das categorias antigas (`IMPLEMENTED_PENDING_VALIDATION` e outras) está na seção 1.

## 1. Categorias

| Categoria | Significado |
|---|---|
| Concluído e comprovado localmente | Implementado e com teste ou execução local registrada (data, commit, resultado). Não equivale a validação em produção. |
| Implementado, mas sem evidência pública | Existe código e, às vezes, execução local, mas falta a evidência que o avaliador consegue ver (GitHub Actions, artifact, URL pública). |
| Parcial | Parte do requisito atendida; a lacuna está descrita. |
| Não implementado | Nenhuma implementação. |
| Não aplicável ao escopo escolhido | Fora do escopo por decisão registrada. |

## 2. Esclarecimentos oficiais da organização (03/12/2026)

Comunicação recebida pela equipe em 03/12/2026. O texto abaixo é o resumo registrado pela equipe, não a transcrição da mensagem.

| Tema | Esclarecimento | Efeito na entrega |
|---|---|---|
| Licenças (itens 9.5 e 13.5) | A vedação alcança componentes incorporados à Solução. Ferramentas usadas só em desenvolvimento, compilação e testes locais podem ser usadas, desde que não sejam incorporadas nem distribuídas, que os componentes entregues tenham licença permitida e que as ferramentas sejam declaradas com suas licenças. LGPL não está entre as licenças vedadas e, segundo a interpretação comunicada, seu uso é autorizado. | `psycopg` e `psycopg-binary` (LGPL-3.0-only) mantidos. Q-LIC-1 decidida. B-1 e B-2 resolvidos quanto a LGPL; ODbL (B-3) continua aberta (`docs/compliance/license-audit.md`, seção 0). |
| Laboratório | O laboratório vulnerável fica isolado e não precisa ser publicado nem executável pelo avaliador. A demo pública apresenta a aplicação funcional. Relatórios, testes e evidências devem estar no repositório público e nos detalhes do projeto. Publicar o código vulnerável é opcional. O Juice Shop deve ser identificado como aplicação de treinamento, com a versão usada. | O laboratório continua fora da imagem e da demo. Falta pôr no repositório público as evidências de execução (seção 4, linha 10). |
| Rede Sepolia | Contratos próprios e transações fictícias em rede de testes são permitidos. | Só registrado como possibilidade autorizada. **Não há integração com Sepolia** nem com outra rede pública; a VERITY aceita só o Anvil local (31337). |
| Uso de IA | A garantia dos termos de uso vale para os resultados de IA incorporados à Solução. Ferramentas usadas só para pesquisa e discussão também devem ser declaradas na página do projeto (item 9.2, vii). | README, seção "Uso de IA no desenvolvimento", revisado. A lista completa precisa ser confirmada pela responsável na página do projeto. |
| Check-in | Basta verificar se o formulário foi submetido. | Sem comprovante no repositório; não declarado como concluído. |

## 3. Evidências de referência

### Execuções locais (WSL Ubuntu 24.04, auditoria de 2026-12-03)

| Verificação | Commit | Data (UTC) | Resultado |
|---|---|---|---|
| Backend, SQLite (`uv run --frozen pytest` em `apps/backend`) | `18b1f4e` | 2026-12-03 20:07 | 1637 aprovados, 170 ignorados (variantes PostgreSQL, sem `VERITY_TEST_POSTGRES_URL`), 0 falhas |
| Frontend (`npx vitest run`) | `bc498da` | 2026-12-03 19:43 | 112 de 112 |
| Offline Signer (`uv run --frozen pytest` em `signer`) | `bc498da` | 2026-12-03 19:43 | 44 de 44 |
| Laboratório (`lab/tests`, Juice Shop isolado, mesmos passos do `security-lab.yml`) | árvore de 2026-12-03 | 2026-12-03 | 13 de 13 (parte de 194 casos: 13 do laboratório, 178 regressões do backend, 3 do frontend) |
| Varredura de segredos (`scripts/scan-secrets.py`, árvore atual) | `bc498da` | 2026-12-03 20:01 | código 0, nenhum achado |
| Monitor do registro (`scripts/check-registry.py --candidate --previous`) | `18b1f4e` | 2026-12-03 20:05 | `VALID`, sequência 3 encadeada com a 2, assinatura válida, vigência de 2026-12-03T20:03:27Z a 2026-12-04T20:03:27Z |

`bc498da` e `18b1f4e` têm o mesmo código de aplicação, por isso os resultados de frontend e signer valem para o `master` atual. Os testes PostgreSQL (170 ignorados) não rodaram nesta data; a última execução em PostgreSQL real é a de 2026-12-02 (`docs/delivery/validation-run-2026-12-02.md`).

### Consultas de leitura na produção

| Data (UTC) | Requisição | Resultado |
|---|---|---|
| 2026-12-03 20:01 | `GET` Render: `/api/v1/health`, `/`, `/api/v1/registry/trust-anchors`, `/api/v1/transactions/catalog` | 200 |
| 2026-12-03 20:01 | `GET` Render: `/api/v1/security-assurance/findings`, `/docs`, `/openapi.json` | 404 (laboratório fora do produto; documentação interativa desligada) |
| 2026-12-03 20:01 | Cabeçalhos de `/` | `Content-Security-Policy`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` |
| 2026-12-03 20:01 | Bundle público `/assets/index-Bu7UlL2K.js` (315 KB) | nenhum padrão de chave privada, URL de banco ou token |
| 2026-12-03 20:03 | `POST /api/v1/verifications` com campo inválido | 422 (`extra_forbidden`, `missing`): validação de entrada ativa |
| 2026-12-03 20:03 | `POST /api/v1/verifications` com `DOMAIN` | `UNABLE_TO_CONFIRM` com `REGISTRY_EXPIRED` (antes da publicação da sequência 3): falha segura |
| 2026-12-04 00:54 | `GET https://verity-vxp8.onrender.com/api/v1/registry/current` | 200, sequência 3, `expires_at` 2026-12-04T20:03:27Z |
| 2026-12-04 00:54 | `GET https://verity-platform-two.vercel.app/` e `/api/v1/registry/current` | 200, título "VERITY by OneMind"; o registro servido pela reescrita da Vercel é a sequência 3 |
| 2026-12-04 00:56 | `GET` anônimo de `github.com/luciana-pereira/verity-platform` e da API do GitHub | 404: o repositório não está público |

Sem evidência acessível: execuções do GitHub Actions (`ci.yml`, `security-lab.yml`, `registry-monitor.yml`) e seus artifacts (`d10-security-report`, `d10-lab-evidence`, `d10-regression-evidence`, `registry-check`). O repositório é privado e a consulta foi anônima.

## 4. Requisitos obrigatórios do D-10

### 1. Verificador de oficialidade contra registro assinado

- **Implementado:** verificação de site, domínio, e-mail, telefone de teste, código de referência e mensagem contra um registro assinado com Ed25519 sobre JCS (RFC 8785), com prefixo de domínio `VERITY-REGISTRY-v1`. Também há sequência anti-rollback, encadeamento por `previous_document_hash`, validade máxima de 24 h e os estados `RECOGNIZED`, `NOT_RECOGNIZED` e `UNABLE_TO_CONFIRM`. Erro, vencimento ou assinatura inválida sempre viram `UNABLE_TO_CONFIRM`. A heurística de phishing é só complementar e não cria estado novo.
- **Arquivos:** `apps/backend/src/verity/trust/domain/` (`validation.py`, `schema.py`, `policy.py`, `phishing.py`), `trust/application/` (`verification.py`, `message.py`, `registry_state.py`), `packages/trust-core/`, `signer/`, `deploy/registry/`, `scripts/check-registry.py` e, no frontend, `registryStatus.ts`, `components/RegistryChip.tsx` e `pages/RegistryPage.tsx`.
- **Evidência:**
  - Suíte do backend e do signer (seção 3).
  - Monitor local: sequência 3 `VALID`.
  - Produção servindo a sequência 3 (2026-12-04 00:54 UTC).
  - Falha segura comprovada em produção com o registro vencido (2026-12-03 20:03 UTC).
- **Limitação:**
  - Assinatura válida não é o mesmo que verificação positiva na demo: uma resposta `RECOGNIZED` na URL pública não foi registrada depois da publicação da sequência 3.
  - O registro vence em 2026-12-04T20:03:27Z (17h03 de 04/12, Brasília) e precisa de renovação manual pela custodiante, também durante a avaliação.
  - Falsos positivos e negativos da heurística de phishing não foram medidos (V-08).
- **Situação:** concluído e comprovado localmente. Publicação do registro comprovada; verificação positiva na demo sem evidência.

### 2. Decodificador de transações em português

- **Implementado:** análise estática de chamadas EVM sintéticas pelo catálogo ABI 1.0.0 e pelo RuleSet 1.0.0 (regras R-TX-001 a R-TX-023). A análise mostra rede, contrato, função, parâmetros, permissões concedidas, movimentações e valores em inteiros, sem `float`. Os textos em português ficam no frontend e são escolhidos por `reason_code`. A única rede aceita é o Anvil local (chain ID 31337).
- **Arquivos:** `apps/backend/src/verity/transaction_intelligence/domain/` (`catalog.py`, `decoding.py`, `rules.py`, `effects.py`, `units.py`, `networks.py`), `presentation/api.py` e `apps/frontend/src/features/transaction-intelligence/`.
- **Evidência:** suíte do backend (inclui `tests/unit/transaction_intelligence/` e `tests/integration/test_transactions_api.py`) e do frontend (seção 3). `GET /api/v1/transactions/catalog` responde 200 em produção, com a rede 31337.
- **Limitação:**
  - Não há integração com redes públicas nem com Sepolia (permitida pela organização, mas não implementada).
  - Não há simulação on-chain nem estado antes e depois (X-07, X-09).
  - Contrato ou endereço não reconhecido fica como `NOT_EVALUATED` (X-04).
  - Uma análise completa na URL pública não foi registrada.
- **Situação:** concluído e comprovado localmente, no escopo Anvil 31337. Redes públicas e simulação: não aplicável ao escopo escolhido.

### 3. Laboratório próprio e isolado com relatório de falhas

- **Implementado:**
  - Alvo: OWASP Juice Shop, aplicação de treinamento deliberadamente vulnerável, v19.0.0, imagem `bkimminich/juice-shop@sha256:2765a26de7647609099a338d5b7f61085d95903c8703bb70f03fcc4b12f0818d`.
  - Isolamento: rede Docker `internal: true`, sem portas publicadas, sem volume nem segredo da VERITY. Uma guarda recusa qualquer alvo diferente de `juice-shop`.
  - Achados: LAB-001 (CWE-89, bypass de login por SQL injection) e LAB-002 (CWE-79, XSS persistente em feedback).
  - Workflow `security-lab.yml` com relatório gerado por `lab/report.py`.
  - O laboratório não faz parte da aplicação publicada.
- **Arquivos:** `lab/compose.yaml`, `lab/Dockerfile`, `lab/tests/`, `lab/findings/LAB-001.md`, `lab/findings/LAB-002.md`, `lab/report.py`, `.github/workflows/security-lab.yml`, `docs/security/d10-lab-test-matrix.md` e ADR-0006.
- **Evidência:** execução local de 2026-12-03 com 13 de 13 (seção 3); `/api/v1/security-assurance/findings` responde 404 em produção.
- **Limitação:**
  - O relatório gerado e os arquivos JUnit (`lab.xml`, `isolation.txt`) não estão versionados.
  - A execução no GitHub Actions não foi comprovada.
  - Só há 2 achados. A matriz do guia (outro perfil, sessão expirada, segredo no código de treino) não está coberta (L-09, L-15).
- **Situação:** implementado, mas sem evidência pública.

### 4. Correções demonstradas por testes automatizados

- **Implementado:** testes de regressão da VERITY para as mesmas classes de falha. `test_sql_injection_regression.py` cobre payloads em canal, mensagem e endereço, além de uma inspeção estática do SQL montado. `xss_regression.test.tsx` usa o mesmo payload do LAB-002.
- **Arquivos:** `apps/backend/tests/integration/test_sql_injection_regression.py`, `apps/frontend/src/test/xss_regression.test.tsx`, `lab/findings/` e `docs/security/d10-lab-test-matrix.md`.
- **Evidência:** as regressões passaram na suíte local (seção 3). Em 2026-12-01, uma prova "falha antes, passa depois" foi feita introduzindo a falha numa cópia em `/tmp`, com scripts fora do repositório (`~/recovery/scripts/254b-before-after.sh` e `262-before-after-xss.sh`).
- **Limitação:**
  - As defesas da VERITY (consultas parametrizadas e ORM; React renderizando texto) **já existiam** antes dos achados. Isso é prevenção comprovada por regressão, não correção de código.
  - O Juice Shop não é corrigido, por ser código de terceiros.
  - A prova "falha antes, passa depois" não é reproduzível a partir do repositório (L-07).
- **Situação:** parcial.

### 5. Rate limiting e validação de entradas

- **Implementado:**
  - Limite de 30 verificações por minuto por cliente, com 429 e `Retry-After`, sem contorno por `X-Forwarded-For`.
  - Corpo máximo de 128 KiB (413), esquemas Pydantic com `extra="forbid"` e limites, e erro 500 genérico.
- **Arquivos:** `apps/backend/src/verity/shared/infrastructure/rate_limit.py`, `http_security.py`, `main.py` e `trust/presentation/api.py`.
- **Evidência:** `tests/integration/test_http_hardening.py`, `tests/unit/test_rate_limit.py` e testes das APIs, dentro da suíte local (seção 3). Validação de entrada observada em produção (422 em 2026-12-03 20:03 UTC).
- **Limitação:** o contador do rate limit fica em memória e vale por processo, ou seja, para instância única. Rate limiting não foi exercitado em produção, por decisão: nenhum teste de carga contra a demo.
- **Situação:** concluído e comprovado localmente.

### 6. Segredos fora do código

- **Implementado:**
  - Segredos só em variáveis de ambiente (`DATABASE_URL` com `sync: false` no `render.yaml`) e logs mascarados.
  - `.dockerignore` em modo lista de permissão, que exclui `*.key`, `*.pem`, `signer/`, `.venv` e o laboratório (exceto `lab/findings`).
  - A chave privada fica só na estação offline da custodiante (ADR-0013).
- **Arquivos:** `scripts/scan-secrets.py`, `.dockerignore`, `Dockerfile`, `render.yaml`, `.env.example` e `shared/infrastructure/logging.py`.
- **Evidência:**
  - Varredura da árvore atual sem achado (2026-12-03 20:01 UTC).
  - Nenhum arquivo `.key` ou `.pem` versionado (`git ls-files`).
  - Bundle público sem padrões de segredo (2026-12-03 20:01 UTC).
  - `tests/unit/test_scan_secrets.py`, `test_logging.py` e `test_config.py` na suíte local.
- **Limitação:** nesta auditoria **não** foram verificados o histórico do Git (`scan-secrets.py --history`), a imagem publicada no Render nem os artifacts do GitHub Actions.
- **Situação:** concluído e comprovado localmente para a árvore atual e o bundle público. Histórico, imagem e artifacts: sem evidência.

### 7. Testes automatizados

- **Implementado:** suítes do backend (SQLite e PostgreSQL), do frontend, do signer, de arquitetura, do laboratório e dos scripts, além dos workflows `ci.yml` e `security-lab.yml`.
- **Evidência:** a seção 3 traz data, commit e quantidade de cada execução, inclusive os 170 testes ignorados.
- **Limitação:** nenhuma execução no GitHub Actions foi comprovada. PostgreSQL real só na rodada de 2026-12-02.
- **Situação:** concluído e comprovado localmente; CI no GitHub sem evidência pública.

### 8. README e documentação

- **Implementado:** README com a seção "Avaliação do D-10", instalação, testes, segurança e limitações, uso de IA e licenças; ADRs; `docs/security/`, `docs/operations/registry-renewal.md`, `docs/delivery/prd-validation-checklist.md`, `docs/compliance/license-audit.md` e `THIRD_PARTY_NOTICES.md`.
- **Evidência:** revisados nesta data para refletir o estado real e os esclarecimentos da seção 2.
- **Limitação:** a lista de ferramentas de IA usadas só para pesquisa e discussão precisa ser confirmada pela responsável. Parte de `docs/` e `specs/` descreve a arquitetura de destino; o estado implementado está em `docs/architecture/current-state.md`.
- **Situação:** parcial, até a confirmação da declaração de IA.

### 9. Deploy

- **Implementado:**
  - Render: um serviço Docker (`render.yaml`, plano free) que serve o frontend e a API na mesma origem, com PostgreSQL no Neon.
  - Vercel: o frontend em `https://verity-platform-two.vercel.app/`, com `/api` reescrito para o Render (`apps/frontend/vercel.json`).
- **Evidência:** consultas de leitura da seção 3. O registro sequência 3 está em `master` e é servido pelo Render e pela Vercel.
- **Limitação:**
  - `autoDeployTrigger: commit` publica qualquer commit em `master` sem esperar os checks.
  - `/api/v1/health` responde 200 mesmo com o registro vencido.
  - Planos gratuitos: hibernação após 15 minutos e sem garantia de disponibilidade.
  - Instância única.
  - O registro precisa ser renovado antes de 04/12 às 17h03 (Brasília) e a cada 24 h durante a avaliação.
- **Situação:** concluído quanto à publicação (comprovada por GET). A demo funcional depende da renovação diária.

### 10. Evidências

- **Disponível no repositório:** `lab/findings/`, `docs/security/d10-lab-test-matrix.md`, `docs/delivery/validation-run-2026-12-02.md`, esta matriz, `docs/delivery/prd-validation-checklist.md` e `deploy/registry/registry.json` (sequência 3).
- **Pendente de obtenção:**
  - Execuções e artifacts do GitHub Actions.
  - Relatório gerado por `lab/report.py`.
  - Logs JUnit do laboratório.
  - Resposta `RECOGNIZED` na demo.
- **Situação:** parcial.

## 5. Detalhamento por item

As linhas abaixo mantêm os IDs da revisão de 2026-12-02, com a situação atualizada.

### Verificação

| ID | Requisito | Situação | Evidência ou lacuna |
|---|---|---|---|
| V-01 | Ed25519 sobre JCS, validação completa | Concluído e comprovado localmente | `validation.py`, `trust-core`; suíte de 2026-12-03 |
| V-02 | Versão, validade e revogação; vencido ou inválido vira `UNABLE_TO_CONFIRM` | Concluído e comprovado localmente | suíte local; falha segura vista em produção em 2026-12-03 20:03 UTC |
| V-03 | Três estados exatos e motivos | Concluído e comprovado localmente | `reason_codes.py`, `content.ts` |
| V-04 | Link, domínio, e-mail, telefone, código e mensagem | Concluído e comprovado localmente | `normalization.py`, `extraction.py`, `message.py` |
| V-05 | Carteira (WALLET) | Parcial | responde `UNABLE_TO_CONFIRM`; Q-TX-5 aberta |
| V-06 | Domínio parecido e mistura de alfabetos | Concluído e comprovado localmente | `signals.py`, `unicode_security.py` |
| V-07 | Cache limitado por `expires_at` | Concluído e comprovado localmente | `registry_state.py` |
| V-08 | Medição de acertos e falsos positivos | Não implementado | sem corpus rotulado |
| V-09 | Tempo de resposta medido | Não implementado | sem medição na demo |
| V-10 | Registro vigente durante a avaliação | Parcial | sequência 3 publicada (2026-12-04 00:54 UTC); vence em 2026-12-04T20:03:27Z; renovação manual diária |
| V-11 | Verificador abre sem login | Implementado, mas sem evidência pública | página abre (200); falta conferir o fluxo em aba anônima |
| V-12 | Heurística de phishing | Concluído e comprovado localmente | `phishing.py`; sem medição de erro (V-08) |
| V-13 | Monitor do registro | Implementado, mas sem evidência pública | execução local; sem execução comprovada no Actions |
| V-14 | Indicador do registro | Concluído e comprovado localmente | `registry_status.test.tsx` (jsdom) |

### Decodificador

| ID | Requisito | Situação | Evidência ou lacuna |
|---|---|---|---|
| X-01, X-02, X-03, X-06, X-08, X-11, X-12, X-13 | Decodificação, exibição, aprovação ilimitada, sem nível "seguro", `SIMULATION_UNAVAILABLE`, sem `float`, validação, efeitos | Concluído e comprovado localmente | suíte de 2026-12-03 |
| X-04 | Contrato não reconhecido | Parcial | `NOT_EVALUATED`; Q-TX-5 |
| X-05 | Resumo em português | Concluído e comprovado localmente | textos por `reason_code` no frontend |
| X-07, X-09 | Simulação em Anvil, estado antes e depois | Implementado, mas sem evidência pública | `apps/evm-simulator/` (branch `feat/evm-simulator`): 69 testes locais com Anvil real em 2026-12-04, incluindo antes e depois, receipt, restauração e concorrência. Publicação depende do ADR-0024 (Proposed) e da regra `40-evm`; sem `VITE_EVM_SIMULATOR_API_URL`, a demo continua sem simulação (FR-TX-14) |
| X-10 | Casos fictícios completos | Parcial | 5 exemplos, sem antes e depois |
| X-14 | Redes Ethereum (1), Polygon (137), BNB Chain (56), Arbitrum One (42161) e Base (8453), somente leitura | Implementado, mas sem evidência pública | Adaptadores do ADR-0020 (Accepted em 2026-12-04) em `transaction_intelligence/infrastructure/evm_rpc.py`; `POST /api/v1/transactions/lookups` e `GET /api/v1/transactions/networks`; seletor de rede e "Consultar uma transação publicada" na tela Transações. Testes locais com RPC simulado e Anvil (chain ID 1) em 2026-12-04. Em produção depende de configurar `EVM_RPC_*` (`docs/operations/evm-rpc.md`); sem isso a rede aparece "não configurada". Sepolia continua fora (não está na D3) |

### Laboratório e defesas

| ID | Requisito | Situação | Evidência ou lacuna |
|---|---|---|---|
| L-01 | Juice Shop v19.0.0 por digest | Concluído e comprovado localmente | `lab/compose.yaml` |
| L-02 | Isolamento de rede, sem portas | Concluído e comprovado localmente | execução local de 2026-12-03 (`internal=true`, nenhuma porta) |
| L-03 | Guarda de alvo | Concluído e comprovado localmente | `test_lab_guard.py`, 8 de 8 |
| L-04 | Massa de teste criada pela equipe | Parcial | dados de demonstração do Juice Shop |
| L-05, L-06 | Reprodução de LAB-001 e LAB-002 | Implementado, mas sem evidência pública | 13 de 13 locais; logs não versionados |
| L-07 | "Falha antes, passa depois" reproduzível pelo repositório | Não implementado | scripts fora do repositório |
| L-08 | Correções com testes | Parcial | regressões comprovam defesas preexistentes |
| L-09, L-15 | Outro perfil, sessão, segredo no código de treino | Não implementado | — |
| L-10 | Rate limiting | Concluído e comprovado localmente | contador por processo |
| L-11 | Validação de entrada | Concluído e comprovado localmente | 422 também visto em produção |
| L-12 | Segredos fora do código | Concluído e comprovado localmente | árvore atual; histórico, imagem e artifacts sem auditoria |
| L-13 | Logs seguros | Concluído e comprovado localmente | `test_logging.py` |
| L-14 | Teste de carga controlado | Não implementado | — |
| L-16 | ASVS só como referência | Concluído e comprovado localmente | revisão textual |
| L-17 | Laboratório no CI | Implementado, mas sem evidência pública | `security-lab.yml`; execução no Actions não comprovada |
| L-18 | Laboratório fora do produto | Concluído e comprovado localmente | 404 em produção (2026-12-03 20:01 UTC) |

### Incident Response

Atualização de 2026-12-04 (branch `feat/evm-simulator`): o modo público com credencial administrativa provisória (ADR-0025, Proposed) está implementado e desligado por padrão, com testes em `tests/integration/test_incident_public_mode.py`; ele não substitui o ADR-0011. I-01 a I-07, I-15 e I-16 estão implementados e cobertos pela suíte local. I-08 e I-11 não estão implementados. I-13 (checkpoint de auditoria assinado) foi implementado localmente em 2026-12-04: exportação no backend, assinatura pelo perfil `AUDIT_CHECKPOINT` do signer e verificação contra a cadeia (`tests/integration/test_audit_checkpoint_flow.py`); falta o agendamento no host isolado e o armazenamento independente dos checkpoints em produção. I-09 e I-12 continuam bloqueados por ADR-0011 e Q-SEC-1..4. I-10 e I-14 são parciais. A API administrativa não tem autenticação e é recusada em `demo-public`.

### Publicação e submissão

| ID | Requisito | Fonte | Situação | Evidência ou lacuna |
|---|---|---|---|---|
| S-01 | Repositório público | 9.2-A (a) | Não implementado | GET anônimo responde 404 (2026-12-04 00:56 UTC) |
| S-02 | Demo pública no navegador | 9.2 (v), 9.2-A (a) | Concluído quanto à publicação | Render e Vercel com 200 (2026-12-04 00:54 UTC) |
| S-03 | Sem baixar, cadastro ou login | 9.2-A (d) | Implementado, mas sem evidência pública | rotas públicas sem autenticação; falta a conferência em aba anônima |
| S-04 | Frontend e backend integrados | 9.2 | Concluído e comprovado localmente | `test_frontend_static.py`; a Vercel serve o registro do Render |
| S-05 | Banco persistente | ADR-0018 | Implementado, mas sem evidência pública | Neon via `DATABASE_URL`; não inspecionado |
| S-06 | Testes após o deploy | Guia | Parcial | só os GETs de leitura da seção 3 |
| S-07 | Vídeo pitch de até 3 min ou slides | 9.2 (iii), 9.2-A (b) | Sem evidência no repositório | conferir na Plataforma |
| S-08 | Declaração de uso de IA | 9.2 (vii) | Parcial | README revisado; lista de ferramentas de pesquisa a confirmar na página do projeto |
| S-09 | Licenças de terceiros | 9.4, 9.5, 13.5 | Concluído quanto a LGPL; ODbL aberta | `THIRD_PARTY_NOTICES.md`, `license-audit.md` |
| S-10 | Links públicos em aba anônima | 9.2-A (c) | Não implementado | depende de S-01 |
| S-11 | Conduta | 9.2-A (e) | Sem evidência | revisar antes de enviar |
| S-12 | Campos do 9.2 e selo "Projeto enviado" | 9.2, 9.2-A (f) | Sem evidência | Plataforma |
| S-13 | Documentação técnica na página do projeto | 9.2 (vi) | Parcial | README atualizado; falta a página |
| S-14 | CI no GitHub | Boa prática | Implementado, mas sem evidência pública | `ci.yml` |
| S-15 | Check-in | 8.3 | Sem evidência | conferir se o formulário foi submetido |

## 6. Riscos

| ID | Risco | Ação |
|---|---|---|
| R-01 | O registro sequência 3 vence em 2026-12-04T20:03:27Z (17h03 em Brasília); a avaliação vai de 05 a 07/12 | Custodiante: `bash scripts/renew-registry.sh` (sem `--init`) antes do vencimento e a cada 24 h, por PR (`docs/operations/registry-renewal.md`) |
| R-02 | LGPL (`psycopg`) | Resolvido pelo esclarecimento de 03/12 (seção 2); manter a declaração |
| R-03 | Repositório privado | Tornar público antes do prazo (9.2-A) |
| R-04 | Evidências do laboratório e do CI fora do repositório | Disparar ou localizar as execuções do Actions e anexar os artifacts ao repositório ou à página do projeto |
| R-05 | `autoDeployTrigger: commit` publica antes dos checks | Mesclar só com os checks verdes; trocar para `checksPass` é uma decisão separada |
| R-06 | ODbL (B-3) sem autorização | Não executar o ETL em modo `publish`; manter o workflow desativado |

## 7. Pendências formais abertas

Q-SEC-1 a Q-SEC-4, P-TR-09, Q-TR-4 e Q-TR-5, Q-TX-5, Q-MEAS-1, Q-EVM-1, aprovação do ADR-0019, ADR-0011 (autenticação) e B-3 (ODbL). Q-LIC-1 foi decidida em 03/12/2026. Q-OPS-1 continua aberta enquanto a renovação depender da custodiante.
