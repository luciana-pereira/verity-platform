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

## Nota — 2026-12-02 (decisão D2: consultas externas isoladas)
Esta nota acrescenta uma regra sem alterar a decisão acima. O **núcleo de decisão** (domínio e casos de uso de Trust, Transaction Intelligence e Incident Response) continua determinístico e **sem rede**. Evidências obtidas de fontes externas só entram por portas e por adaptadores isolados em pacotes próprios (ADR-0020): o resultado de uma fonte externa pode acrescentar sinais, motivos e a indicação de análise parcial, mas **nunca** produz `RECOGNIZED`, que continua exigindo correspondência no registro assinado. LLM e IA generativa permanecem proibidos para decidir.
