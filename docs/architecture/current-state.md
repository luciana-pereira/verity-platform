# VERITY: estado atual da implementação

Fonte versionada de "como funciona hoje" (QA-MT-04). Atualizar ao concluir entregas que alterem contratos, fluxos, dependências, eventos, schema ou infraestrutura. Planos e decisões ficam em `docs/` e `specs/`; este documento descreve apenas o que existe. Regras técnicas: `docs/delivery/engineering-rules.md`.

## Resumo
- Produto: VERITY by OneMind, HackLab Glina, Desafio 10.
- Fase: implementação. Entregues: Fatia 1 (Shared Kernel), Fatia 2A (caminho de verificação Trust, D-F2-1), Fatia 2B (código de referência, `MESSAGE_TEXT` e sinais Unicode, D-2B-1) e Fatia 3 (Offline Signer, CLI local).
- Não existem ainda: `WALLET`, publicação, aprovação dupla, sessões, rate limit, rotação de chave, frontend (`apps/frontend/`), contratos (`contracts/`) nem infraestrutura (`infra/`).
- Todos os requisitos e controles estão `planned`, exceto SC-22 (isolamento do laboratório), que está `pending official lab`. Laboratório: `pending official lab`.

## Arquitetura implementada
`apps/backend/` (Python 3.12, FastAPI) contém o Shared Kernel (`src/verity/shared`), o contexto Trust (`src/verity/trust`, Fatias 2A e 2B) e a raiz de composição (`src/verity/main.py`). Arquitetura alvo: `docs/architecture/blueprint.md` e `docs/architecture/directory-tree.md`.

| Módulo | Função |
|---|---|
| `shared/config.py` | `Settings` tipado (`APP_ENV`, `DATABASE_URL` só `sqlite:///`, `LOG_LEVEL`, `TRUST_ANCHORS_PATH`, `REGISTRY_DOCUMENT_PATH`, P-TR-01 a P-TR-03 só configuráveis para baixo); não lê chave privada |
| `shared/kernel/` | `ClockPort`, IDs UUID v4 (Q-DM-3), cadeia de auditoria (ADR-0012) sobre o JCS de `trust-core`, envelope de eventos de integração (CN-32), rótulos de métricas agregadas (CN-31) |
| `shared/infrastructure/` | Logs JSON de uma linha com redação; ORM e engine SQLite; `SqlAuditLog`; outbox com despachante e consumidor idempotente; contadores |
| `trust/domain/` | Modelo; schema v1 estrito (passo 12 com regras de código, D-2B-9); validação do documento nos 12 passos do design §6; normalização ADR-0010 (`URL_ORIGIN`, `DOMAIN`, `EMAIL`, `PHONE_TEST`, `INSTITUTION_REFERENCE_CODE`; host IP recusado; `WALLET` gera `INPUT_TYPE_NOT_SUPPORTED`); política de estado §7 com detalhes do código e canais vinculados; `IdentifierExtractor` por tokens (sem rede, DNS nem LLM; não desfaz ofuscação); sinais `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` (nunca mudam o estado; não emitidos para `RECOGNIZED`) |
| `trust/application/` | `TrustRegistryState` (cache `min(TTL, expires_at)`, marca d'água, `CACHE_EXPIRED`); `VerifyIdentifier` (falha não prevista gera `UNABLE_TO_CONFIRM`; índice de hosts por documento); `VerifyMessage` (até 10 000 caracteres e 20 identificadores, duplicatas fundidas após normalização, `SCHEME_ASSUMED`, `CODE_CHANNEL_MISMATCH`, sem estado para a mensagem); `PublicRegistry` |
| `trust/infrastructure/` | Fontes de arquivo somente leitura; marca d'água SQL com UPDATE condicional; auditoria e `RollbackDetected` na mesma transação; contador por estado e motivo principal; adaptadores Ed25519 (`trust_core.ed25519`), WHATWG URL (`ada-url`) e UTS #39 (`unicode_security.py`, dados Unicode 15.0.0 conferidos por SHA-256) |
| `trust/presentation/` | Rotas públicas de verificação e do registro (ver Contratos) |
| `main.py` | Composição; `GET /api/v1/health`; `X-Request-ID`; `/docs` e `/openapi.json` desligados em `demo-public`; respostas 422 sem eco do conteúdo enviado |

Portas (DR-02, D-ARCH-1): `trust/application/ports.py` para casos de uso (`TrustAnchorSource`, `RegistryDocumentSource`, `TrustStateStore`, `VerificationCounter`); `trust/domain/ports.py` para serviços de domínio (`UrlParserPort`, `UnicodeSecurityPort`, `SignatureVerifierPort`); `ClockPort` no Shared Kernel.

`packages/trust-core/` contém `trust_core.jcs` (RFC 8785, biblioteca padrão, Q-DEP-2), `trust_core.envelope` (bytes assinados, `key_id`, `document_hash`, base64url; D-F2-2) e `trust_core.ed25519` (somente verificação, `cryptography`, Q-DEP-3; o pacote raiz não o importa). Vetores em `packages/trust-core/test-vectors/`; vetores WHATWG/IDNA em `apps/backend/tests/vectors/wpt/`; terceiros listados em `THIRD_PARTY_NOTICES.md`. O backend consome o trust-core pelo caminho `../../packages/trust-core/src` (pytest, mypy, `alembic.ini`, `PYTHONPATH`), sem empacotamento.

`signer/` (Offline Signer, ADR-0013) é uma CLI local com ambiente próprio (`signer/pyproject.toml` e `signer/uv.lock`, mesmas versões fixadas: `cryptography` 50.0.2). Comandos `keygen` (Ed25519, PKCS#8 PEM cifrado com senha, `0600`, sem sobrescrever), `sign` (valida schema v1, vigência, `key_id` e documento anterior; resumo e confirmação explícita; envelope `{payload, signature, key_id}` via `trust_core`; registro local de assinaturas sem segredos) e `verify` (`trust_core.ed25519`). Não importa `apps/backend` nem usa rede, banco ou variáveis de ambiente. Demonstração de ponta a ponta com o backend: `scripts/demo-offline-signer.sh`.

Executar em `apps/backend`: `PYTHONPATH=src:../../packages/trust-core/src uv run uvicorn verity.main:create_app --factory`. Testes (incluem os de `trust-core`): `uv run pytest`, `uv run ruff check . ../../packages/trust-core`, `uv run mypy`.

## Contratos, eventos e dados
- HTTP:
  - `GET /api/v1/health`.
  - `POST /api/v1/verifications`: `{input_type, value}` → `state`, `reason_codes`, `registry_version`, `checked_at`, `next_safe_action` e `reference_code` opcional `{display_label, bound_channels[{channel_type, value, display_label, state, reason_code}]}`; `Cache-Control: no-store`.
  - `POST /api/v1/verifications/message`: `{text}` → `{items[], notices[], state, checked_at, next_safe_action}` (D-2B-6); o texto não é persistido nem registrado.
  - `GET /api/v1/registry/current` e `GET /api/v1/registry/trust-anchors` (503 quando indisponível).
  - Erros de validação: 422 `{"detail": [{"type", "loc", "msg"}]}`, sem `input` nem `ctx`.
- Arquivos (D-F2-3): âncoras `{registry_id, trust_epoch, keys: [{key_id, public_key, status}]}`; documento `{payload, signature, key_id}` no schema v1, assinatura base64url sem padding sobre `VERITY-REGISTRY-v1` + 0x0A + JCS.
- Eventos: `RollbackDetected` produzido pela outbox ao rejeitar rollback; nenhum consumidor existe.
- Auditoria: `REGISTRY_DOCUMENT_REJECTED` para rollback e conflito de sequência, ator `system:trust-verifier`.
- Métrica: `verification_completed` por estado e motivo principal (D-F2-5), sem identificador; em mensagens, um incremento por item ou um por `NO_IDENTIFIER_FOUND` (D-2B-11).
- Schema (Alembic): `0001_shared_kernel` (`shared_audit_log` e `shared_audit_checkpoints` com triggers que bloqueiam UPDATE e DELETE, `shared_outbox` com CHECK `ck_outbox_integration_only`, `shared_processed_events`, `shared_metric_counters`); `0002_trust_watermarks` (`trust_watermarks`).

## Dependências externas
Fixadas em `apps/backend/pyproject.toml` e `apps/backend/uv.lock` (com hashes, `exclude-newer` 2026-11-21). Q-DEP-1: FastAPI 0.165.0, Uvicorn 0.54.0, SQLAlchemy 2.1.9, Alembic 1.20.1, pydantic-settings 2.16.3; dev: pytest 9.2.0, httpx 0.28.1, Ruff 0.17.6, mypy 2.4.1. Q-DEP-3: cryptography 50.0.2 (com cffi 2.1.1 e pycparser 3.12). Q-DEP-4: ada-url 4.1.1. Dados Unicode 15.0.0 versionados (D-2B-3), sem dependência Python. `pip-audit` 2.10.1 roda via `uvx` sobre `uv export`. Nenhum serviço externo nem chamada de rede.

## Limites conhecidos
- Checkpoints de auditoria ainda sem assinatura; truncamento após o último checkpoint não é detectável (ADR-0012).
- Sem rate limit na verificação pública (Q-TR-5, fatia de Security).
- Sinais Unicode são heurísticos: não detectam typosquatting nem homóglifos fora do `confusables.txt`; ausência de sinal não indica segurança.
- Posições `start`/`end` de `MESSAGE_TEXT` são índices de code point.
- Cache do documento em memória (instância única).
- O documento da demo é assinado localmente pelo Offline Signer; não há publicação automática no backend (D-F2-3: arquivos somente leitura).

## Decisões vigentes
Fonte única: `docs/architecture/decision-register.md`. ADRs aceitos: ADR-0001 a ADR-0017 em `docs/architecture/decisions/`. Repositório: configurações locais de ferramentas de desenvolvimento não são versionadas (D-REPO-1).
