# Rodada de validação de 2026-12-02

Registro do que foi **executado** e do resultado exato, sobre a árvore de trabalho que originou os commits desta rodada (HEAD de partida `4e90d5f`, branch `feat/incident-response`). Ambiente: WSL Ubuntu-24.04, Python 3.12 (uv, `--frozen`), Node 24.22.3, npm 11.19.1, Docker 29.7.2. Nenhum resultado foi inferido: o que não foi executado aparece em "Não executado".

## Executado

| Verificação | Comando (resumo) | Resultado |
|---|---|---|
| Regras de arquitetura | `uv run --frozen pytest tests/architecture` (em `apps/backend`) | Saiu com código 0, todos aprovados |
| Backend, SQLite, com `trust-core` | `uv run --frozen pytest` (em `apps/backend`) | **1188 aprovados, 119 ignorados** (os testes marcados `postgres`), 0 falhas, 5 avisos, 80 s |
| Backend, PostgreSQL real (`postgres:17-alpine`, descartável) | `bash scripts/test-postgres.sh` | **1024 aprovados**, 0 ignorados, 0 falhas, 7 avisos, 112 s. A contagem difere da anterior porque esta execução cobre só `tests/` (1024 testes, todos rodando também em PostgreSQL), sem os testes de `packages/trust-core` |
| Migrations em SQLite temporário | `alembic upgrade head`, `downgrade 0003_incident_response`, `upgrade head`, `current` | Os quatro com código 0; `current` = `0005_trust_active_incidents (head)`. O banco temporário foi apagado |
| Signer | `uv run --frozen pytest`; `ruff check .` | **44 aprovados**; Ruff sem apontamentos |
| Frontend | `npm run typecheck`; `npm test`; `npm run build` | Typecheck sem erros; **9 arquivos e 71 testes aprovados**; build concluído |
| Segredos na árvore | `python3 scripts/scan-secrets.py` | "Varredura de segredos (árvore atual): nenhum achado" |

## Executado, com apontamentos (não corrigidos)

**Ruff** (`ruff check . ../../packages/trust-core`): **10 apontamentos**, todos corrigíveis automaticamente.
- `migrations/env.py:3` e `:7`: ordem de imports (I001) e `noqa` sem efeito (RUF100).
- `apps/backend/src/verity/shared/infrastructure/outbox.py:133`: sem quebra de linha final (W292).
- Ordem de imports (I001) em: `tests/architecture/test_migrations.py`, `tests/integration/test_incident_response_api.py`, `test_incident_response_repository.py`, `test_outbox_wiring.py`, `test_trust_incident_projection.py`, `tests/unit/test_rate_limit_rules.py` e `tests/unit/trust/test_incident_projection.py`.

**mypy** (modo estrito): **12 erros em 4 arquivos**.
- `src/verity/incident_response/application/ports.py:55` e `tests/unit/incident_response/test_application.py:121`: o método `list` do repositório sombreia o tipo `list[...]` usado depois na mesma classe (`valid-type`).
- `tests/unit/incident_response/test_domain.py:208`: comparação de tuplas sem sobreposição de tipos (`comparison-overlap`).
- `src/verity/trust/infrastructure/incident_events.py:137` a `146`: a variável `row` do laço de reconstrução é reutilizada com dois tipos (`OutboxRow` e `TrustActiveIncidentRow`).

Avisos de execução (não falham): o `Result.tuples()` usado em `incident_response/infrastructure/repository.py:300` está obsoleto no SQLAlchemy 2.1; o `TestClient` do Starlette avisa sobre `httpx`.

Esses apontamentos **fazem o job de lint do CI falhar** até serem corrigidos. Todos os testes passam apesar deles.

## Não executado nesta rodada

`mypy` do signer; `uv lock --check` do backend e do signer; `pip-audit`; `npm audit`; varredura de segredos no histórico (`--history`); `scripts/smoke-image.sh` (imagem de publicação); testes do laboratório (`lab-tests`); validação na URL pública; CI no GitHub.

## Leitura correta

Esta rodada comprova que o código **passa nos testes existentes** nos ambientes acima. Não comprova a demo pública, o laboratório, a medição de acertos e de tempo, nem o comportamento de produção. A promoção de linhas de `IMPLEMENTED_PENDING_VALIDATION` para `VALIDATED` em `docs/delivery/d10-completion-matrix.md` ainda depende de arquivar os logs completos e de executar o que está em "Não executado".
