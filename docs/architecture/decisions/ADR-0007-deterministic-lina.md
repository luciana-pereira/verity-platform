# ADR-0007: Lina como guia educativa determinística

- Status: Accepted
- Data: 2026-11-28

## Contexto

A experiência precisa explicar resultados técnicos em linguagem simples sem criar falsa certeza.

## Decisão

Lina apresenta mensagens pré-aprovadas selecionadas por estado e `reason_codes`. Ela não executa análise, não classifica investimentos, não recomenda ativos e não transforma `NOT_RECOGNIZED` em acusação de fraude.

## Consequências

- Sem custo ou latência de LLM.
- Mensagens são auditáveis e testáveis.
- Novos idiomas exigem revisão humana das traduções.
- Usar a mascote apenas conforme o kit oficial, preservando cores e proporções.
