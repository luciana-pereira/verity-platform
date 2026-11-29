# ADR-0008: Nenhum LLM na decisão de segurança

- Status: Accepted
- Data: 2026-11-28

## Contexto

Decisões sobre autenticidade, autorização e risco precisam ser determinísticas e reproduzíveis.

## Decisão

Não usar LLM para decidir se um canal é oficial, se uma transação é segura ou se um evento é fraude. O MVP não depende de API paga nem de modelo local. Uma futura IA poderá resumir evidências já calculadas, com rótulo explícito e sem poder de ação.

## Consequências

- Menor superfície de ataque e menor custo.
- Explicações são previsíveis e podem ser testadas.
- Não oferecer conversa livre como se fosse aconselhamento financeiro.
