# VERITY: diagnóstico técnico do estado atual

Data: 2026-12-02. Branch: `feat/incident-response` (tip `047bd29`). Diagnóstico somente leitura: nenhum código, configuração, migração ou banco foi alterado. Os resultados abaixo vêm da leitura do código e de uma execução real do código com o registro de `deploy/registry/` em SQLite temporário (TestClient, fora do repositório).

Vocabulário de status: IMPLEMENTADO E VALIDADO / IMPLEMENTADO, MAS NÃO VALIDADO / PARCIALMENTE IMPLEMENTADO / NÃO IMPLEMENTADO / NÃO FOI POSSÍVEL CONFIRMAR.

## 1. Resumo executivo

- A validação de domínios e e-mails é determinística e compara por **igualdade exata** o par (tipo do canal, valor normalizado) contra um registro assinado (Ed25519) carregado de arquivos. Não há consulta a DNS, WHOIS, reputação ou internet.
- O PostgreSQL (ou SQLite) **não guarda os canais confiáveis**. Guarda apenas marca d'água anti-rollback, incidentes ativos projetados, auditoria, outbox, métricas e o módulo Incident Response. A fonte de verdade é o arquivo `registry.json` embutido na imagem.
- Os 4 casos pedidos produzem, no registro de `deploy/registry/`, o resultado esperado, **desde que o tipo de entrada correto seja usado** (ver seção 7).
- Causas prováveis de resultados "incorretos" percebidos (seção 11): tipo de entrada errado na UI (padrão é "Site", que rejeita domínio nu); domínio nu em texto livre é ignorado em silêncio; parte local do e-mail é sensível a maiúsculas; `www.`/subdomínios não equivalem ao domínio registrado; o registro expira em 24 h (2026-12-03T10:23:46Z), e depois disso tudo vira UNABLE_TO_CONFIRM; não existe estado "REVOKED" (é `NOT_RECOGNIZED` + `CHANNEL_REVOKED`).
- Não há ML, LLM ou NLP. Lina é um roteador por palavras-chave com respostas fixas.
- Suíte executada: backend 1188 passed/119 skipped; frontend 71 testes; Ruff (10) e mypy (12) com achados não corrigidos.

## 2. Arquitetura implementada

- Modular Monolith (FastAPI + SQLAlchemy 2 + Alembic), contextos Trust & Identity, Transaction Intelligence, Security Assurance, Incident Response, mais `shared` (auditoria, outbox, métricas, rate limit) e `lina_chat`.
- Trust em camadas: `domain/` (normalização, extração, política, validação, sinais), `application/` (`verification.py`, `message.py`, `registry_state.py`), `infrastructure/` (`file_sources.py`, `sql_trust_state.py`, `unicode_security.py`, `incident_events.py`), `presentation/api.py`.
- Assinatura e canonicalização em `packages/trust-core`; assinador separado em `apps/signer` (estação do custodiante).
- Frontend React + TypeScript + Vite em `apps/frontend`.
- Incident Response publica eventos via outbox; Trust projeta incidentes ativos em `trust_active_incidents` (migrações 0003 a 0005; head `0005_trust_active_incidents`).
- Status: IMPLEMENTADO E VALIDADO nos testes automatizados executados (seção 12); publicação em Render/Neon NÃO FOI POSSÍVEL CONFIRMAR (docs dizem não executada).

## 3. Fluxo frontend → backend → persistência

1. `apps/frontend/src/App.tsx` tem dois modos.
   - "Mensagem": textarea + código de referência opcional → `POST /api/v1/verifications/message` `{text}`; o código vai por `POST /api/v1/verifications` com `INSTITUTION_REFERENCE_CODE`.
   - "Instituição": seletor de tipo (`content.ts INPUT_TYPES`: URL_ORIGIN [padrão, "Site (endereço completo)"], DOMAIN, EMAIL, PHONE_TEST, INSTITUTION_REFERENCE_CODE) + valor → `POST /api/v1/verifications {input_type, value}`.
   - Chip de status: `GET /api/v1/registry/current`.
2. Cliente HTTP em `src/api.ts` (`verifyIdentifier`, `verifyMessage`, `fetchRegistryStatus`). Erro de rede ou resposta inválida vira UI de UNABLE_TO_CONFIRM.
3. Backend: `trust/presentation/api.py` (router `/api/v1`) → `VerifyIdentifier.execute` (`application/verification.py`) ou `VerifyMessage` (`application/message.py`).
4. `VerifyIdentifier`: valida `input_type` ∈ `ChannelType` (senão INPUT_INVALID) → `normalize` (`domain/normalization.py`) → `check` → `decide` (`domain/policy.py`).
5. Estado do registro: `TrustRegistryState` (`application/registry_state.py`) com cache em memória `min(300 s, expires_at)`; fontes lidas de arquivo (`infrastructure/file_sources.py`, ≤5 MiB); marca d'água no banco (`infrastructure/sql_trust_state.py`).
6. Persistência por requisição: auditoria e contadores agregados (estado + motivo primário, sem identificador). Texto da mensagem e identificadores não são persistidos.

Status: IMPLEMENTADO E VALIDADO (testes de integração `tests/integration/test_trust_api.py`, `test_trust_2b_api.py`).

## 4. Validação de domínios e e-mails

Respostas às 17 perguntas da seção 2.2:

| # | Pergunta | Resposta |
|---|---|---|
| 1 | Componente que recebe a entrada | `App.tsx` (modo Instituição ou Mensagem). |
| 2 | Endpoint | `POST /api/v1/verifications` (identificador) e `POST /api/v1/verifications/message` (texto). |
| 3 | Serviço | `VerifyIdentifier` / `VerifyMessage`, com `domain/policy.py decide`. |
| 4 | Repositório/fonte | `TrustRegistryState` com fontes de arquivo (`file_sources.py`) e `sql_trust_state.py` só para a marca d'água. |
| 5 | PostgreSQL, arquivo ou cache | Arquivo (verdade) + cache em memória (≤300 s). Banco só para anti-rollback. |
| 6 | O que há no banco | `trust_watermarks`, `trust_active_incidents`, `shared_audit_log`, `shared_audit_checkpoints`, `shared_outbox`, `shared_processed_events`, `shared_metric_counters`, `ir_incidents`, `ir_incident_events`. Nenhum canal confiável. |
| 7 | Origem dos dados | `deploy/registry/registry.json` + `anchors.json`, assinados e copiados para a imagem (`Dockerfile:43`; env `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH`, `Dockerfile:32-33`). Não há seeders. |
| 8 | Inserir/atualizar/revogar/expirar | Somente gerando novo registro assinado (`scripts/renew-registry.sh`, estação do custodiante, assinador, commit + push dispara deploy). Revogar = entrada com status REVOKED em novo registro de sequência maior. Expirar = `expires_at` (máx. 24 h). |
| 9 | Normalização | Seção abaixo. |
| 10 | Critério de comparação | Igualdade exata de (`channel_type`, valor normalizado), `policy.py:102-113`. Sem raiz de domínio, subdomínio, prefixo ou distância de edição. |
| 11 | Assinatura/âncoras/validade/sequência | 12 passos em `domain/validation.py`: Ed25519 sobre `VERITY-REGISTRY-v1` + 0x0A + JCS; schema; `key_id`/âncoras; validade ≤24 h; skew 60 s; expiração estrita; rollback e conflito de sequência. |
| 12 | Banco fora do ar | `SQLAlchemyError` → `StateStoreUnavailableError` → `REGISTRY_UNAVAILABLE` (fecha por padrão), salvo cache válido. |
| 13 | Cache | Mantém resultado até `min(300 s, expires_at)`. Cache expirado + fonte fora → `CACHE_EXPIRED` + `REGISTRY_UNAVAILABLE`. |
| 14 | Como saem os resultados | EXACT_MATCH: entrada ACTIVE e `not_before ≤ agora < expires_at`. NO_MATCH: nenhum par igual. CHANNEL_REVOKED: entrada REVOKED (estado `NOT_RECOGNIZED`). UNABLE_TO_CONFIRM: registro inválido/expirado/indisponível, entrada inválida, esquema não suportado, WALLET. Entrada expirada/ainda não válida: `ENTRY_EXPIRED`/`ENTRY_NOT_YET_VALID` (NOT_RECOGNIZED). |
| 15 | Internet/DNS/WHOIS/reputação | Nenhum. Teste de arquitetura `test_no_llm_dns_or_network_anywhere_in_backend` (nível de import). |
| 16 | Dados usados | Somente o registro assinado e o tipo/valor informado. |
| 17 | Observação | Não existe estado "REVOKED". Estados: `RECOGNIZED`, `NOT_RECOGNIZED`, `UNABLE_TO_CONFIRM` (ADR-0009). |

### Normalização (`domain/normalization.py`)

- `URL_ORIGIN`: só `https`; descarta caminho, query, fragmento e porta padrão; rejeita userinfo, IP, caracteres de controle. Domínio nu como URL_ORIGIN → UNABLE_TO_CONFIRM `INPUT_INVALID`. `http://` → `UNSUPPORTED_SCHEME`.
- `DOMAIN`: WHATWG/IDNA (`ada-url`), minúsculas, sem esquema.
- `EMAIL`: domínio normalizado; **parte local preservada com caixa** (`test_normalization`: `Atendimento@GLINA.example` → `Atendimento@glina.example`).
- `PHONE_TEST`: E.164 após remover separadores.
- Código de referência: NFKC, maiúsculas, sem separadores, 6–32 `[A-Z0-9]`.
- `WALLET`: `INPUT_TYPE_NOT_SUPPORTED`.

### Extração em modo mensagem (`domain/extraction.py`)

Extrai apenas URLs `http(s)://`, tokens `www.` (`SCHEME_ASSUMED`, https), e-mails, códigos com prefixo do registro (`GLN`) contendo dígito, telefones `+E.164` e carteiras. Limites: 10000 caracteres, 20 identificadores, deduplicação após normalizar. **Domínio nu (`glina.example`) em texto livre não é extraído** e não gera aviso (só `NO_IDENTIFIER_FOUND` se nada for encontrado). Ofuscação (`hxxp`, `[.]`) não é revertida.

### Sinais de semelhança (`domain/signals.py`, `infrastructure/unicode_security.py`)

Skeleton UTS #39 contra hosts ACTIVE do registro (Unicode 15.0.0, dados verificados por SHA-256), `MIXED_SCRIPT` por rótulo. Sinais nunca mudam o estado e não são emitidos para RECOGNIZED. Sem detecção de typosquatting por distância de edição.

Status: IMPLEMENTADO E VALIDADO (testes de unidade e integração), com limitações na seção 11.

## 5. Fonte de verdade

Registro assinado `deploy/registry/registry.json` (schema_version "1", registry_id `verity-demo`, trust_epoch 1, sequence 2, emitido 2026-12-02T10:23:46Z, expira 2026-12-03T10:23:46Z, `code_prefixes ["GLN"]`) e `anchors.json` (uma chave pública ACTIVE `ed25519:52d459…`). Entradas:

| id | tipo | valor | status |
|---|---|---|---|
| e-site | URL_ORIGIN | `https://glina.example` | ACTIVE |
| e-dom | DOMAIN | `glina.example` | ACTIVE |
| e-mail | EMAIL | `atendimento@glina.example` | ACTIVE |
| e-old | EMAIL | `antigo@glina.example` | REVOKED |
| e-tel | PHONE_TEST | `+5511999990000` | ACTIVE |
| c-ok | INSTITUTION_REFERENCE_CODE | `GLN202611` | ACTIVE (vinculado a e-site, e-mail, e-old) |

Não há WALLET. Dados sintéticos (domínio `.example`). Status: IMPLEMENTADO E VALIDADO (carga e validação testadas; execução real confirmada).

## 6. Registro assinado

- Assinatura Ed25519 sobre `VERITY-REGISTRY-v1` + 0x0A + JCS; chave privada só na estação do custodiante (`~/.verity-signer`), nunca no repositório.
- Renovação manual por `scripts/renew-registry.sh`; validade máxima 24 h (P-TR-01). Commit + push em `deploy/registry` dispara deploy (`autoDeployTrigger: commit` no Render).
- Risco operacional: se ninguém renovar, após a expiração toda verificação retorna UNABLE_TO_CONFIRM (`REGISTRY_EXPIRED`). Registrado como Q-OPS-1.
- Anti-rollback: marca d'água em `trust_watermarks`.
- Status: IMPLEMENTADO E VALIDADO (testes de validação); renovação em produção NÃO FOI POSSÍVEL CONFIRMAR.

## 7. Diagnóstico dos 4 casos

Execução real (registro sequência 2, SQLite temporário):

| Caso | Entrada | Resultado real | Avaliação |
|---|---|---|---|
| 1 | EMAIL `atendimento@glina.example` | `RECOGNIZED` [EXACT_MATCH] | Correto. |
| 2 | EMAIL `antigo@glina.example` | `NOT_RECOGNIZED` [CHANNEL_REVOKED] | Correto. Não há estado "REVOKED". |
| 3 | DOMAIN `glina.example` | `RECOGNIZED` [EXACT_MATCH] | Correto com tipo Domínio. Com tipo URL (padrão da UI) → `UNABLE_TO_CONFIRM` [INPUT_INVALID]. Em mensagem de texto é ignorado. |
| 4 | EMAIL `support@glina.tech` | `NOT_RECOGNIZED` [NO_MATCH] | Correto: não consta no registro sintético. Não prova fraude. DOMAIN `glina.tech` também NO_MATCH. |

Variações observadas:

- URL_ORIGIN `https://glina.example` e `https://glina.example/login?x=1` → RECOGNIZED (só a origem é comparada).
- URL_ORIGIN `http://glina.example` → UNABLE_TO_CONFIRM [UNSUPPORTED_SCHEME].
- URL_ORIGIN/DOMAIN recebendo e-mail → UNABLE_TO_CONFIRM [INPUT_INVALID].
- EMAIL `Atendimento@glina.example` → NOT_RECOGNIZED [NO_MATCH]; `atendimento@GLINA.example` → RECOGNIZED.
- DOMAIN `www.glina.example`, `mail.glina.example` → NO_MATCH; `https://glina.example.evil.example` → NO_MATCH.
- Cirílico `glina.exаmple` → NOT_RECOGNIZED [NO_MATCH, LOOKALIKE_SUSPECTED, MIXED_SCRIPT]; `gl1na.example` → NO_MATCH apenas.
- PHONE_TEST `+55 11 99999-0000` → RECOGNIZED; código `gln-2026-11` → RECOGNIZED; WALLET → UNABLE_TO_CONFIRM [INPUT_TYPE_NOT_SUPPORTED].
- Mensagens: "Escreva para atendimento@glina.example ou acesse glina.example" → só o e-mail é avaliado. "Acesse www.glina.example agora" → `https://www.glina.example` NOT_RECOGNIZED [NO_MATCH, SCHEME_ASSUMED]. "https://glina.example e antigo@glina.example" → RECOGNIZED + CHANNEL_REVOKED. "GLN202611 … +5511999990000" → código RECOGNIZED com `CODE_CHANNEL_MISMATCH` (telefone não vinculado ao código), telefone RECOGNIZED. Resultado de mensagem: `state=None`, `notices=[]`.

Atenção: o teste `test_states` em `tests/integration/test_trust_api.py` usa `atendimento@glina.example` como REVOKED em um registro de teste próprio. É outra fixture; no registro de `deploy/` esse endereço é ACTIVE. Isso pode confundir quem compara teste e demo.

## 8. Chatbot Lina

- Endpoint `POST /api/v1/lina-chat/messages` (≤2000 caracteres, campos extras proibidos, `no-store`, bucket de rate limit próprio de 30/min).
- `lina_chat/domain/router.py`: casamento por palavra-chave/substring em texto normalizado. Ordem: frases de recusa de autenticidade, 6 tópicos, saudação, fora de escopo. 9 respostas fixas em `catalog.py`; fonte citada: cartilha.cert.br.
- Não decide autenticidade, não persiste nem registra a pergunta (`test_lina_chat_api.py:90`).
- Frontend: poses e falas por regras (`linaContext.ts`, `transaction-intelligence/lina.ts`, `components/Lina.tsx`).
- Lacuna documental: o chat de texto livre não está coberto por ADR-0007/0008 nem pelas specs.
- Status: IMPLEMENTADO E VALIDADO (testes), como roteador por regras.

## 9. IA/ML realmente implementadas

Nenhuma. Não há biblioteca de ML/NLP, arquivo de modelo, chamada de rede nem LLM. Risco de transações usa regras determinísticas R-TX-001..023. Lina usa templates por palavra-chave. ADR-0008 proíbe LLM em decisão. O teste de arquitetura é de nível de import, não varre dependências instaladas.

Status: NÃO IMPLEMENTADO (ML/IA); regras determinísticas IMPLEMENTADO E VALIDADO.

## 10. Parciais e não implementadas

- Análise de transação: só estática (catálogo v1 F-01..F-03, F-06; `SIMULATION_UNAVAILABLE`). Sem Anvil, `EvmNodePort` nem contratos. R-TX-005..007 não avaliadas (sem WALLET no Trust; Q-TX-5 aberta). PARCIALMENTE IMPLEMENTADO.
- Autenticação (ADR-0011): NÃO IMPLEMENTADO. API de administração de incidentes é opt-in (`INCIDENT_ADMIN_API_ENABLED`, recusada em demo-public); dispatcher do outbox opt-in (`OUTBOX_DISPATCHER_ENABLED`).
- Rate limit em memória, instância única. PARCIALMENTE IMPLEMENTADO.
- Laboratório: Juice Shop por digest em `lab/compose.yaml` (rede interna, sem portas); 2 achados (LAB-001/002); scripts de prova fora do repositório. PARCIALMENTE IMPLEMENTADO.
- Publicação Render/Neon e URL pública: NÃO FOI POSSÍVEL CONFIRMAR.
- Medição de falsos positivos e meta de 10 s: NÃO IMPLEMENTADO (Q-MEAS-1).
- Detecção de typosquatting, equivalência de subdomínio, extração de domínio nu: NÃO IMPLEMENTADO.

## 11. Problemas, inconsistências e limitações

Não corrigidos (sem autorização).

Validação de domínio/e-mail:

1. Tipo padrão da UI é "Site (endereço completo)"; um domínio nu digitado ali retorna UNABLE_TO_CONFIRM `INPUT_INVALID`. Causa mais provável de "resultado incorreto" no caso 3.
2. Domínio nu em texto livre é ignorado em silêncio, sem aviso quando há outro identificador na mesma mensagem.
3. Parte local do e-mail é sensível a maiúsculas: `Atendimento@glina.example` dá NO_MATCH. Não há teste que registre essa consequência.
4. `www.` e subdomínios não equivalem ao domínio registrado (por design, igualdade exata); o usuário vê NO_MATCH.
5. Casamento de URL ignora caminho e query (só origem).
6. `gl1na.example` e similares sem mistura de scripts não geram sinal de semelhança.
7. Código de referência RECOGNIZED pode coexistir com `CODE_CHANNEL_MISMATCH` para canal não vinculado.
8. Registro expira em 24 h; sem renovação tudo vira UNABLE_TO_CONFIRM. O repositório atual expira em 2026-12-03T10:23:46Z.
9. Fixture de teste (`atendimento@glina.example` REVOKED) difere do registro de `deploy/` (ACTIVE).
10. Não existe estado "REVOKED"; o pedido do usuário o cita como estado.

Outros:

11. `WALLET` aparece no mapa de rótulos da UI, mas é não suportado no Trust.
12. `ReasonCode.TIMEOUT` nunca é produzido.
13. README: afirma que rate limit cobre só rotas de verificação (desatualizado: cobre transações, Lina e escritas de incidentes); contagem de 692 testes é histórica.
14. `psycopg` LGPL (Q-LIC-1); renovação do registro (Q-OPS-1).
15. Ruff: 10 erros (`migrations/env.py` I001 e RUF100; `outbox.py:133` W292; I001 em 7 arquivos de teste). CI de lint falhará até correção.
16. mypy: 12 erros (`incident_response/application/ports.py:55` e `tests/unit/incident_response/test_application.py:121` método `list` sombreia tipo; `test_domain.py:208` comparison-overlap; `trust/infrastructure/incident_events.py:137-146` variável `row` reutilizada).
17. Avisos: `Result.tuples()` obsoleto (`repository.py:300`), depreciação do TestClient/httpx.
18. Havia um `.gitignore` local modificado (adicionava uma pasta local de ferramenta) e não commitado, por conflito com D-REPO-1; a alteração foi revertida e a exclusão passou a ser feita por configuração local do Git, fora do repositório.
19. Commits intermediários não foram validados individualmente; validação foi feita na árvore final.
20. `origin/master` (`eb49292`, PR #9) já contém `4e90d5f`; os novos commits exigem novo PR.

## 12. Evidências de código e testes

Executado em 2026-12-02 (registro em `docs/delivery/validation-run-2026-12-02.md`):

- Backend (`apps/backend`, SQLite): `uv run --frozen pytest` → 1188 passed, 119 skipped, 5 warnings, 80 s. `tests/architecture` → exit 0.
- PostgreSQL: `bash scripts/test-postgres.sh` → 1024 passed (só `tests/`; testes de trust-core fora), 112 s.
- Signer: pytest 44 passed, ruff ok.
- Frontend: typecheck ok, vitest 9 arquivos/71 testes, build ok.
- Alembic: upgrade head / downgrade 0003 / upgrade / current em SQLite temporário, exit 0, head `0005_trust_active_incidents`.
- Varredura de segredos na árvore: sem achados.
- Não executados: mypy do signer, `uv lock --check`, pip-audit, npm audit, varredura de segredos no histórico, smoke da imagem, testes do laboratório, URL pública, CI.

Testes que sustentam o fluxo de verificação: `tests/unit/trust/test_policy.py` (`test_state_table`), `test_normalization.py` (incl. caixa do e-mail, `test_lookalikes_and_subdomains_do_not_normalize_to_registered_origin`, `test_rejections`), `test_extraction.py` (`test_extraction_vectors`; `"hxxp://glina[.]example e glina[.]example"` → `[]`; sem vetor para `glina.example` puro), `test_message.py`, `test_registry_state.py`, `test_signals.py`, `test_unicode_security.py`, `tests/integration/test_trust_api.py`, `test_trust_2b_api.py`. Lacunas: nenhum teste para domínio nu em mensagem, nem para a consequência da caixa na parte local.

## 13. Matriz funcionalidades × status

| Funcionalidade | Status |
|---|---|
| Verificação de identificador (URL, DOMAIN, EMAIL, PHONE_TEST, código) | IMPLEMENTADO E VALIDADO |
| Verificação de mensagem (extração) | IMPLEMENTADO E VALIDADO (limitação: domínio nu ignorado) |
| Normalização | IMPLEMENTADO E VALIDADO |
| Registro assinado Ed25519 + âncoras + anti-rollback | IMPLEMENTADO E VALIDADO |
| Cache e falha fechada (banco/fonte fora) | IMPLEMENTADO E VALIDADO |
| Canais confiáveis no banco | NÃO IMPLEMENTADO (por design; fonte é arquivo) |
| Sinais de semelhança Unicode | IMPLEMENTADO E VALIDADO |
| Detecção de typosquatting | NÃO IMPLEMENTADO |
| Consulta DNS/WHOIS/reputação | NÃO IMPLEMENTADO (proibido por design) |
| Renovação do registro | IMPLEMENTADO, MAS NÃO VALIDADO em produção |
| Lina chat (roteador por regras) | IMPLEMENTADO E VALIDADO |
| IA/ML/LLM | NÃO IMPLEMENTADO |
| Análise estática de transação | PARCIALMENTE IMPLEMENTADO |
| Simulação EVM (Anvil) | NÃO IMPLEMENTADO |
| Incident Response (ciclo de vida, API, outbox) | IMPLEMENTADO E VALIDADO (testes automatizados) |
| Projeção de incidentes no Trust | IMPLEMENTADO E VALIDADO (testes automatizados) |
| Autenticação | NÃO IMPLEMENTADO |
| Rate limit | PARCIALMENTE IMPLEMENTADO (memória, instância única) |
| Frontend | IMPLEMENTADO E VALIDADO (vitest, build) |
| Laboratório | PARCIALMENTE IMPLEMENTADO |
| Deploy Render/Neon/URL pública | NÃO FOI POSSÍVEL CONFIRMAR |
| Lint (Ruff) e tipagem (mypy) | IMPLEMENTADO, MAS NÃO VALIDADO (22 achados abertos) |
| Auditoria de dependências e histórico | NÃO FOI POSSÍVEL CONFIRMAR (não executada) |

## 14. Conclusão técnica

O motor de verificação funciona como especificado: determinístico, fail-closed, sem rede, com fonte de verdade em registro assinado. Nos 4 casos, o código produz os resultados esperados no registro de `deploy/`. Os resultados que parecem incorretos vêm de quatro pontos: o tipo de entrada padrão da UI rejeita domínio nu, o domínio nu em mensagem é ignorado, a parte local do e-mail diferencia maiúsculas, e a comparação é exata (sem `www.`/subdomínio). Há também a expiração de 24 h do registro, que muda tudo para UNABLE_TO_CONFIRM sem renovação.

Recomendações (não aplicadas, dependem de autorização): decidir se o tipo padrão deve aceitar domínio nu ou detectar o tipo; avisar quando um domínio nu for ignorado em mensagem; decidir a regra de caixa da parte local (RFC trata como dependente do servidor); adicionar testes para esses casos; corrigir Ruff/mypy antes do CI; atualizar o README; abrir novo PR para `master`.
