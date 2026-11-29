# ADR-0004: SQLite no MVP; PostgreSQL como evolução

- Status: Accepted
- Data: 2026-11-28

## Contexto

A demonstração é pequena e precisa rodar localmente sem infraestrutura paga.

## Decisão

Usar SQLite com SQLAlchemy 2 e Alembic. Isolar persistência por repositórios/portas. Definir PostgreSQL como opção de evolução, não requisito do MVP.

## Consequências

- Setup simples e sem serviço adicional.
- SQLite é limitado para múltiplas instâncias e concorrência elevada.
- Não afirmar escalabilidade horizontal com SQLite.
