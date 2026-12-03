# Operação do ETL regulatório (CVM e BCB)

Decisão: ADR-0022. Fontes: `docs/domain/regulatory-sources.md`.

## Como roda
Workflow `regulatory-etl.yml`: diário às 02:00 UTC (23:00 em São Paulo) e `workflow_dispatch`.

| Modo | Quando | Banco | Credencial |
|---|---|---|---|
| `dry-run` | padrão no disparo manual | SQLite temporário com `alembic upgrade head` | nenhuma |
| `publish` | agendamento e disparo manual explícito | `DATABASE_URL` (secret) | secret |

Em `publish` o workflow **não** executa migrations. A migration `0006` é aplicada pelo entrypoint do app (`alembic upgrade head`). Se as tabelas `trust_reg_*` não existem, a CLI sai com código 2.

O workflow tem permissões mínimas, `concurrency` sem cancelamento, timeout, até 2 tentativas por execução e `--check-freshness` ao final. Entradas manuais passam por `env`, não por interpolação no shell. O resumo do job (`$GITHUB_STEP_SUMMARY`) lista resultado por dataset sem CNPJ nem dados pessoais.

## CLI
Em `apps/backend`, com `PYTHONPATH=src:../../packages/trust-core/src`:

```
python -m verity.trust.infrastructure.regulatory.cli \
  [--dataset all|cvm-intermed|cvm-cia-aberta|bcb-processos-autorizacao] \
  [--trigger SCHEDULE|MANUAL] [--force] [--check-freshness] [--stale-after-days N]
```
Lê somente `DATABASE_URL`. Códigos de saída: 0 sucesso; 1 falha ou dados atrasados; 2 banco não preparado ou configuração inválida.

## Estados e códigos
Estado da execução: `PUBLISHED`, `UNCHANGED` (mesmo hash, idempotente), `FAILED`, `SKIPPED_LOCKED` (outra execução tem o lease).

| Código de falha | Significado |
|---|---|
| `SOURCE_UNAVAILABLE` | rede, timeout ou HTTP de erro |
| `INVALID_RESPONSE` | resposta fora do esperado (tipo, tamanho) |
| `CORRUPT_ARCHIVE` | ZIP inválido ou grande demais |
| `UNEXPECTED_ENCODING` | não é ISO-8859-1 esperado |
| `SCHEMA_CHANGED` | cabeçalho ou colunas obrigatórias mudaram |
| `INVALID_FORMAT` | estrutura ilegível |
| `EMPTY_SOURCE` | nenhum registro |
| `DUPLICATE_KEYS` | chave de registro repetida |
| `TOO_MANY_REJECTIONS` | mais de 2% rejeitados |
| `SUSPICIOUS_SHRINK` | base encolheria mais de 30% |
| `PUBLISH_FAILED` | erro na transação de publicação (rollback; versão anterior mantida) |
| `UNEXPECTED` | erro não classificado |

Em qualquer falha a última versão publicada continua valendo. Falha em uma fonte não impede as outras.

## Reprocessar
Disparo manual do workflow em `publish`, ou CLI com `--dataset <nome> --force`. `--force` ignora só a comparação de hash; as validações e os limites continuam.

## Concorrência
Cada dataset tem um lease (`lease_run_id`, `lease_expires_at`, 30 minutos) adquirido por `UPDATE` condicional. Quem não consegue termina como `SKIPPED_LOCKED`. Um lease expirado pode ser retomado.

## Configurar o GitHub
1. Repositório, Settings, Secrets and variables, Actions, New repository secret: nome `DATABASE_URL`, valor a URL do PostgreSQL de publicação (`postgresql://...`). Nunca em arquivo, issue ou log.
2. Preferir um papel de banco com `SELECT, INSERT, UPDATE, DELETE` somente nas tabelas `trust_reg_*` (o `DELETE` esvazia o staging). Não usar o dono do banco. Esse papel ainda não foi criado.
3. Conferir que o PostgreSQL aceita conexões do GitHub Actions (IPs variáveis); no Neon isso depende do plano e da lista de IPs.
4. O workflow precisa estar no **branch padrão**. Agendamentos só rodam a partir dele, podem atrasar e ficam desativados após 60 dias sem atividade no repositório.
5. Notificações de falha chegam pelo e-mail do GitHub a quem acompanha o workflow. Ausência de execução é detectada por `GET /api/v1/regulatory/status` ou pela CLI com `--check-freshness` (sai com 1 se estiver atrasado).
6. Primeiro teste: disparo manual em `dry-run`, depois em `publish` com o app já migrado.

## Monitorar
- `GET /api/v1/regulatory/status`: idade e estado por dataset.
- `--check-freshness`: usa `REGULATORY_STALE_AFTER_DAYS` (padrão 3).
- Tabela `trust_reg_runs`: histórico (fonte, hash, contagens, resultado, código de erro).

## Estado de validação
A lógica foi executada localmente contra as fontes reais (execução 1 publicou os três datasets; execução 2 resultou em `UNCHANGED`). O workflow em si ainda não rodou no GitHub; só há teste estático do YAML.
