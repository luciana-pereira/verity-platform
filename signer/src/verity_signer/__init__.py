"""VERITY Offline Signer (ADR-0013; docs/delivery/engineering-rules.md §7).

Sem rede, banco nem serviços da aplicação. Entrada e saída por arquivo. Não importa
`apps/backend` (DR-06); compartilha só `packages/trust-core/`.
"""
