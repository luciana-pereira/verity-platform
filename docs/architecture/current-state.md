# VERITY: estado atual da implementação

Fonte versionada de "como funciona hoje" (QA-MT-04). Atualizar ao concluir entregas que alterem contratos, fluxos, dependências, eventos, schema ou infraestrutura. Planos e decisões ficam em `docs/` e `specs/`; este documento descreve apenas o que existe. Regras técnicas: `docs/delivery/engineering-rules.md`.

## Resumo
- Produto: VERITY by OneMind, HackLab Glina, Desafio 10.
- Fase: implementação. Entregues: Fatia 1 (Shared Kernel), Fatia 2A (caminho de verificação Trust, D-F2-1), Fatia 2B (código de referência, `MESSAGE_TEXT` e sinais Unicode, D-2B-1), Fatia 3 (Offline Signer, CLI local) e a interface web de verificação (`apps/frontend/`, D-FE-1 a D-FE-3), servida pelo backend.
- Também existem: suporte a PostgreSQL (ADR-0018), rate limit e endurecimento da camada HTTP, procedimento de renovação do registro assinado e os arquivos de publicação no Render (imagem Docker e Blueprint). A publicação no Render **ainda não foi realizada**. Existe também a análise estática de transações EVM sintéticas (Transaction Intelligence, D-TX-1), com API, tela e Lina; sem simulação, sem perfis de contrato e sem reconhecimento de contrapartes.
- Não existem ainda: `WALLET`, publicação do registro pelo backend, aprovação dupla, sessões, autenticação, rotação de chave, telas de incidente e evidências, textos em inglês e espanhol, contratos (`contracts/`) nem infraestrutura (`infra/`).
- Todos os requisitos e controles estão `planned`, exceto SC-22 (isolamento do laboratório), que está `pending official lab`. Laboratório: `pending official lab`.

## Arquitetura implementada
`apps/backend/` (Python 3.12, FastAPI) contém o Shared Kernel (`src/verity/shared`), o contexto Trust (`src/verity/trust`, Fatias 2A e 2B) e a raiz de composição (`src/verity/main.py`). Arquitetura alvo: `docs/architecture/blueprint.md` e `docs/architecture/directory-tree.md`.

| Módulo | Função |
|---|---|
| `shared/config.py` | `Settings` tipado (`APP_ENV`, `DATABASE_URL` `sqlite:///` ou `postgresql://` normalizada para `postgresql+psycopg://` (ADR-0018), `LOG_LEVEL`, `RATE_LIMIT_VERIFICATION_PER_MINUTE`, `TRUSTED_PROXY_HOPS`, `MAX_REQUEST_BODY_BYTES`, `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH`, `FRONTEND_DIST_PATH` opcional (D-FE-2), P-TR-01 a P-TR-03 só configuráveis para baixo); não lê chave privada |
| `shared/kernel/` | `ClockPort`, IDs UUID v4 (Q-DM-3), cadeia de auditoria (ADR-0012) sobre o JCS de `trust-core`, envelope de eventos de integração (CN-32), rótulos de métricas agregadas (CN-31) |
| `shared/infrastructure/` | Logs JSON de uma linha com redação; ORM e engine para SQLite e PostgreSQL (`create_db_engine`, triggers somente inserção por dialeto); `SqlAuditLog`; outbox com despachante e consumidor idempotente; contadores; `rate_limit.py` (janela deslizante em memória, instância única); `http_security.py` (cabeçalhos de segurança, limite de corpo, rate limit por cliente, erro 500 genérico) |
| `trust/domain/` | Modelo; schema v1 estrito (passo 12 com regras de código, D-2B-9); validação do documento nos 12 passos do design §6; normalização ADR-0010 (`URL_ORIGIN`, `DOMAIN`, `EMAIL`, `PHONE_TEST`, `INSTITUTION_REFERENCE_CODE`; host IP recusado; `WALLET` gera `INPUT_TYPE_NOT_SUPPORTED`); política de estado §7 com detalhes do código e canais vinculados; `IdentifierExtractor` por tokens (sem rede, DNS nem LLM; não desfaz ofuscação); sinais `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` (nunca mudam o estado; não emitidos para `RECOGNIZED`) |
| `trust/application/` | `TrustRegistryState` (cache `min(TTL, expires_at)`, marca d'água, `CACHE_EXPIRED`); `VerifyIdentifier` (falha não prevista gera `UNABLE_TO_CONFIRM`; índice de hosts por documento); `VerifyMessage` (até 10 000 caracteres e 20 identificadores, duplicatas fundidas após normalização, `SCHEME_ASSUMED`, `CODE_CHANNEL_MISMATCH`, sem estado para a mensagem); `PublicRegistry` |
| `trust/infrastructure/` | Fontes de arquivo somente leitura; marca d'água SQL com UPDATE condicional; auditoria e `RollbackDetected` na mesma transação; contador por estado e motivo principal; adaptadores Ed25519 (`trust_core.ed25519`), WHATWG URL (`ada-url`) e UTS #39 (`unicode_security.py`, dados Unicode 15.0.0 conferidos por SHA-256) |
| `trust/presentation/` | Rotas públicas de verificação e do registro (ver Contratos) |
| `transaction_intelligence/` | Domínio puro (modelo, catálogo v1.0.0, validação com EIP-55, decodificação, `RuleSet` v1.0.0); caso de uso `AnalyzeTransaction`; adaptador Keccak-256 (`pycryptodome`, D-TX-DEP-1); rotas públicas. Sem simulador, sem banco e sem rede |
| `main.py` | Composição; `GET /api/v1/health`; `X-Request-ID`; `/docs` e `/openapi.json` desligados em `demo-public`; respostas 422 sem eco do conteúdo enviado; com `FRONTEND_DIST_PATH`, monta o build do frontend em `/` depois das rotas da API, com os cabeçalhos de segurança de D-FE-2 |

Portas (DR-02, D-ARCH-1): `trust/application/ports.py` para casos de uso (`TrustAnchorSource`, `RegistryDocumentSource`, `TrustStateStore`, `VerificationCounter`); `trust/domain/ports.py` para serviços de domínio (`UrlParserPort`, `UnicodeSecurityPort`, `SignatureVerifierPort`); `ClockPort` no Shared Kernel.

`packages/trust-core/` contém `trust_core.jcs` (RFC 8785, biblioteca padrão, Q-DEP-2), `trust_core.envelope` (bytes assinados, `key_id`, `document_hash`, base64url; D-F2-2) e `trust_core.ed25519` (somente verificação, `cryptography`, Q-DEP-3; o pacote raiz não o importa). Vetores em `packages/trust-core/test-vectors/`; vetores WHATWG/IDNA em `apps/backend/tests/vectors/wpt/`; terceiros listados em `THIRD_PARTY_NOTICES.md`. O backend consome o trust-core pelo caminho `../../packages/trust-core/src` (pytest, mypy, `alembic.ini`, `PYTHONPATH`), sem empacotamento.

`signer/` (Offline Signer, ADR-0013) é uma CLI local com ambiente próprio (`signer/pyproject.toml` e `signer/uv.lock`, mesmas versões fixadas: `cryptography` 50.0.2). Comandos `keygen` (Ed25519, PKCS#8 PEM cifrado com senha, `0600`, sem sobrescrever), `sign` (valida schema v1, vigência, `key_id` e documento anterior; resumo e confirmação explícita; envelope `{payload, signature, key_id}` via `trust_core`; registro local de assinaturas sem segredos) e `verify` (`trust_core.ed25519`). Não importa `apps/backend` nem usa rede, banco ou variáveis de ambiente. Demonstração de ponta a ponta com o backend: `scripts/demo-offline-signer.sh`.

`apps/frontend/` (D-FE-1) é uma aplicação React 19, TypeScript `strict` e Vite, com `package-lock.json` próprio e Node 24. Não tem estado nem regra de negócio: envia o texto ou o identificador para `POST /api/v1/verifications` e `POST /api/v1/verifications/message`, lê `GET /api/v1/registry/current` para mostrar a vigência do registro e exibe o `state`, os `reason_codes` e a `next_safe_action` recebidos. A mensagem pode vir com um código de referência opcional, verificado em uma segunda chamada. Falha de rede, resposta fora do contrato (inclusive um `payload` de registro incompleto) ou status de erro resultam em "Não foi possível confirmar", nunca em estado positivo. O texto da mensagem não é guardado no navegador. Há três temas (Claro, Escuro e Alto contraste); só o tema escolhido é gravado em `localStorage`. Módulos: `src/api.ts` (cliente e validação do contrato), `src/content.ts` (textos e motivos), `src/theme.ts`, `src/linaContext.ts` e `src/components/` (`ResultCard`, `Lina`, `Logo`, `ThemeSwitcher`). A tela "Analisar transação" fica em `src/features/transaction-intelligence/`; o cliente só exibe o que a API devolve e não calcula risco.

A Lina (D-FE-3) usa somente os 10 PNGs originais do kit oficial do Hacklab Glina em `apps/frontend/src/assets/lina/`, sem edição; os SHA-256 estão em `SOURCES.md` e um teste os confere. A pose e a fala vêm de regras fixas por contexto e `reason_codes` (`src/linaContext.ts`), sem LLM.

Distribuição estática (D-FE-2): `npm run build` gera `apps/frontend/dist/`; com `FRONTEND_DIST_PATH` apontando para ele, o FastAPI serve o frontend na mesma origem da API (`/` e `/assets/`), com `Content-Security-Policy`, `X-Content-Type-Options` e `Referrer-Policy`, sem CORS. Sem a variável, só a API é servida; com um diretório inexistente, a aplicação não inicia. Em desenvolvimento do frontend, `npm run dev` serve em `127.0.0.1:5173` e faz proxy de `/api` para `127.0.0.1:8000`.

Execução local com um comando: `bash scripts/dev.sh` (opção `--tampered` para um registro adulterado). O script carrega o NVM, confere Node 24, Python 3.12 e as dependências (`uv sync --frozen`, `npm ci` quando faltam), gera chave e registro sintéticos num diretório temporário fora do repositório, aplica as migrações num banco temporário, compila o frontend e inicia o backend somente em `127.0.0.1` (porta 8000 ou `VERITY_PORT`). Ao encerrar com Ctrl+C, para o servidor e apaga os dados temporários.

Executar só o backend, em `apps/backend`: `PYTHONPATH=src:../../packages/trust-core/src uv run uvicorn verity.main:create_app --factory`. Testes (incluem os de `trust-core`): `uv run pytest`, `uv run ruff check . ../../packages/trust-core`, `uv run mypy`. Frontend, em `apps/frontend`: `npm ci`, `npm run typecheck`, `npm test`, `npm run build`.

## Contratos, eventos e dados
- HTTP:
  - `GET /api/v1/health`.
  - `POST /api/v1/verifications`: `{input_type, value}` → `state`, `reason_codes`, `registry_version`, `checked_at`, `next_safe_action` e `reference_code` opcional `{display_label, bound_channels[{channel_type, value, display_label, state, reason_code}]}`; `Cache-Control: no-store`.
  - `POST /api/v1/verifications/message`: `{text}` → `{items[], notices[], state, checked_at, next_safe_action}` (D-2B-6); o texto não é persistido nem registrado.
  - `GET /api/v1/registry/current` e `GET /api/v1/registry/trust-anchors` (503 quando indisponível).
  - `POST /api/v1/transactions/analyses` (`chain_id`, `from`, `to`, `value` e `data` em texto, `simulate`): `ANALYZED` com `mode` `STATIC`, `call`, as 23 regras com `outcome` e evidência, `summary`, `simulation` e `limitations`, ou `REJECTED` com o motivo e o campo, sem eco; `Cache-Control: no-store`; limite próprio de 30 por minuto; nada é gravado. `GET /api/v1/transactions/catalog`.
  - Erros de validação: 422 `{"detail": [{"type", "loc", "msg"}]}`, sem `input` nem `ctx`.
- Arquivos (D-F2-3): âncoras `{registry_id, trust_epoch, keys: [{key_id, public_key, status}]}`; documento `{payload, signature, key_id}` no schema v1, assinatura base64url sem padding sobre `VERITY-REGISTRY-v1` + 0x0A + JCS.
- Eventos: `RollbackDetected` produzido pela outbox ao rejeitar rollback; nenhum consumidor existe.
- Auditoria: `REGISTRY_DOCUMENT_REJECTED` para rollback e conflito de sequência, ator `system:trust-verifier`.
- Métrica: `verification_completed` por estado e motivo principal (D-F2-5), sem identificador; em mensagens, um incremento por item ou um por `NO_IDENTIFIER_FOUND` (D-2B-11).
- Schema (Alembic): `0001_shared_kernel` (`shared_audit_log` e `shared_audit_checkpoints` com triggers que bloqueiam UPDATE e DELETE, `shared_outbox` com CHECK `ck_outbox_integration_only`, `shared_processed_events`, `shared_metric_counters`); `0002_trust_watermarks` (`trust_watermarks`).

## Dependências externas
Fixadas em `apps/backend/pyproject.toml` e `apps/backend/uv.lock` (com hashes, `exclude-newer` 2026-11-21). Q-DEP-1: FastAPI 0.165.0, Uvicorn 0.54.0, SQLAlchemy 2.1.9, Alembic 1.20.1, pydantic-settings 2.16.3; ADR-0018: psycopg[binary] 3.3.9 (LGPL-3.0-only); dev: pytest 9.2.0, httpx 0.28.1, Ruff 0.17.6, mypy 2.4.1. Q-DEP-3: cryptography 50.0.2 (com cffi 2.1.1 e pycparser 3.12). Q-DEP-4: ada-url 4.1.1. D-TX-DEP-1: pycryptodome 4.5.0 (só Keccak-256). Dados Unicode 15.0.0 versionados (D-2B-3), sem dependência Python. `pip-audit` 2.10.1 roda via `uvx` sobre `uv export`. Nenhum serviço externo nem chamada de rede.

Frontend: fixadas em `apps/frontend/package.json` e `apps/frontend/package-lock.json` (138 pacotes, com integridade). Execução (no build): React 19.3.1, React DOM 19.3.1 e Scheduler 0.28.0. Desenvolvimento: TypeScript 7.0.2, Vite 8.3.8, `@vitejs/plugin-react` 6.3.0, Vitest 5.1.1, Testing Library (`@testing-library/react` 16.3.3), jsdom 31.0.1 e os tipos do React. Sem fontes nem imagens externas; os assets da Lina estão descritos em `THIRD_PARTY_NOTICES.md`. `npm audit` roda manualmente.

## Limites conhecidos
- Checkpoints de auditoria ainda sem assinatura; truncamento após o último checkpoint não é detectável (ADR-0012).
- O rate limit (30 verificações por minuto por cliente, P-TR-11) cobre só as duas rotas públicas de verificação, e o contador é local ao processo: com mais de uma instância o limite efetivo seria multiplicado. Não há limite por identidade nem por login (não há autenticação).
- Rate limit no Render: com `TRUSTED_PROXY_HOPS=1`, conexões novas escapavam do limite (auditoria de 2026-12-01). A correção (D-HTTP-2, `CF-Connecting-IP`) tem testes, mas ainda não foi publicada nem conferida na URL real (`docs/delivery/deploy-render.md`).
- Sinais Unicode são heurísticos: não detectam typosquatting nem homóglifos fora do `confusables.txt`; ausência de sinal não indica segurança.
- Posições `start`/`end` de `MESSAGE_TEXT` são índices de code point.
- Cache do documento em memória (instância única).
- O documento da demo é assinado localmente pelo Offline Signer; não há publicação automática no backend (D-F2-3: arquivos somente leitura).
- O frontend é testado com jsdom e por uma verificação HTTP do build servido pelo FastAPI; não há teste automatizado em navegador real, medição de contraste nem auditoria de acessibilidade. A verificação visual dos três temas foi manual.
- A meta de verificar um canal em menos de 10 segundos não foi medida.
- O frontend só tem português; não há catálogos de inglês e espanhol.
- O CI (`.github/workflows/ci.yml`) foi validado com `actionlint`, mas ainda não foi executado no GitHub; as mesmas verificações rodam localmente.
- Banco: os testes de persistência e de API rodam em SQLite e em PostgreSQL 17 real (`scripts/test-postgres.sh`); no ambiente publicado o banco é um PostgreSQL do Neon, acessado pela URL Direct (D-DEPLOY-2), cujo plano gratuito suspende o compute após 5 min sem uso e não tem backups agendados; quem tem privilégio de dono do banco pode remover os triggers somente inserção. Nada foi executado contra o Neon: a compatibilidade (TLS com `sslmode=require` e `channel_binding=require`, advisory lock, migrations) foi verificada com um PostgreSQL 17 local.
- Banco indisponível: um registro ainda não validado (início do processo ou cache expirado) fica indisponível (503) e as verificações respondem `UNABLE_TO_CONFIRM`. Um registro já validado e em cache continua respondendo (por exemplo, `RECOGNIZED`) até o fim do cache, no máximo 5 minutos (P-TR-02), sem gravar a contagem agregada. Observado com PostgreSQL real em `scripts/smoke-image.sh`.
- O registro assinado da demonstração vale no máximo 24 h e é renovado pela custodiante com `scripts/renew-registry.sh`; o repositório não traz um registro assinado nem chave, só o modelo `deploy/registry/registry-template.json`.

## Decisões vigentes
Fonte única: `docs/architecture/decision-register.md`. ADRs aceitos: ADR-0001 a ADR-0018 em `docs/architecture/decisions/`. Repositório: configurações locais de ferramentas de desenvolvimento não são versionadas (D-REPO-1).
