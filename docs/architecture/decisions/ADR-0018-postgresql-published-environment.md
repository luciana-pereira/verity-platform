# ADR-0018: PostgreSQL no ambiente publicado; SQLite no desenvolvimento local

- Status: Accepted (decisão da fase P0, aprovada pela responsável)
- Data: 2026-11-30
- Relação: complementa o ADR-0004, que previa PostgreSQL como evolução quando a publicação justificasse.

## Contexto

A demonstração pública será hospedada no Render. O armazenamento de arquivos de uma instância web gratuita não deve ser tratado como persistente (a confirmar nas condições do serviço na data da publicação). Com SQLite em disco efêmero, cada reinício apagaria a auditoria encadeada, os contadores e a marca d'água anti-rollback. Sem a marca d'água, um registro antigo, ainda dentro da validade, voltaria a ser aceito.

O ADR-0004 definia SQLite no MVP e deixava PostgreSQL como opção de evolução, e `shared/config.py` recusava qualquer URL que não fosse SQLite até existir uma decisão própria. Esta é essa decisão.

## Decisão

- `DATABASE_URL` aceita `sqlite:///` (desenvolvimento e testes locais, padrão) e `postgresql://` ou `postgres://` (ambiente publicado). As duas últimas formas, que serviços como o Render fornecem, são normalizadas para `postgresql+psycopg://`. Qualquer outro esquema é recusado, e a mensagem de erro nunca repete a URL (ela pode conter senha).
- Driver: `psycopg[binary]` 3.3.9, versão exata (política Q-DEP-1). O mesmo schema e as mesmas migrations Alembic servem aos dois bancos; nenhum modelo ORM muda.
- Triggers somente inserção (ADR-0012) por dialeto: no SQLite, `RAISE(ABORT)`; no PostgreSQL, uma função PL/pgSQL e triggers `BEFORE UPDATE`, `BEFORE DELETE` e `BEFORE TRUNCATE` nas duas tabelas de auditoria. Nos dois bancos o erro é da classe de integridade e a mensagem contém `append-only`, de modo que a aplicação e os testes tratam os dois igualmente.
- Migrations no PostgreSQL executam sob `pg_advisory_lock`, para que duas instâncias subindo ao mesmo tempo não migrem juntas.
- Timeouts (regra de backend): conexão 10 s, comando 15 s na aplicação e 120 s nas migrations; pool de 5 conexões mais 5 de excedente, com validação da conexão antes do uso.
- Falha fechada: com o banco inacessível, a marca d'água não pode ser lida nem avançada. Um registro que ainda não foi validado (início do processo ou cache expirado) fica "indisponível" (`REGISTRY_UNAVAILABLE`, HTTP 503 em `/registry/current`) e as verificações respondem `UNABLE_TO_CONFIRM`. Um registro já validado e em cache continua valendo até o fim do cache (P-TR-02, no máximo 5 minutos): nesse intervalo as respostas saem dele, e a contagem agregada pode não ser gravada, porque o contador nunca altera o resultado entregue. Uma falha do banco nunca produz, por si só, um reconhecimento positivo.
- Testes: a mesma suíte de persistência roda nos dois bancos (fixture `database_url` parametrizada). O PostgreSQL de teste é real: `scripts/test-postgres.sh` sobe um container descartável, e o CI usa um serviço PostgreSQL. Sem servidor, as variantes `postgres` são ignoradas, nunca simuladas.
- Continua uma única instância do backend (cache do registro em memória e rate limit local). PostgreSQL não habilita múltiplas instâncias.

## Alternativas descartadas

- **SQLite em disco persistente:** exige plano pago de hospedagem.
- **SQLite em disco efêmero:** perde auditoria, contadores e marca d'água a cada reinício.
- **pg8000 (BSD, Python puro):** evita LGPL, mas tem menos adoção e menor desempenho; o psycopg 3 é o driver de referência do SQLAlchemy 2.
- **asyncpg:** a aplicação é síncrona.
- **psycopg2:** versão legada.

## Consequências

- `psycopg` é LGPL-3.0-only e o wheel binário embute bibliotecas nativas (libpq, OpenSSL, Kerberos, LDAP) com licenças próprias. O uso é como biblioteca, sem modificação; o inventário está em `THIRD_PARTY_NOTICES.md`.
- Dois dialetos para manter. O CI e o script local exercitam os dois.
- Quem tem privilégio de dono do banco pode remover os triggers. Eles são defesa adicional; a auditoria detecta alteração até o último checkpoint, não garante imutabilidade (ADR-0012).
- A disponibilidade, o prazo de validade e o armazenamento do plano gratuito de PostgreSQL do provedor mudam com o tempo e devem ser conferidos no serviço na data da publicação; este ADR não os assume.
- O desenvolvimento local continua sem nenhum serviço adicional.
