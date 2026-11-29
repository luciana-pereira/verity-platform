# ADR-0002: DDD, Clean Architecture e Ports & Adapters

- Status: Accepted
- Data: 2026-11-28

## Contexto

Os quatro domínios possuem regras distintas e precisam ser testados sem framework, banco ou nó EVM.

## Decisão

Organizar cada contexto em `domain`, `application`, `infrastructure` e `presentation`. O domínio não importa frameworks nem adaptadores concretos. Casos de uso dependem de portas.

## Consequências

- Regras e invariantes podem ser testadas isoladamente.
- Há algum custo de abstração; evitar interfaces genéricas sem consumidor real.
- Não criar camadas vazias nem abstrair CRUD trivial prematuramente.
