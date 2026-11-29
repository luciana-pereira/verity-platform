# ADR-0006: Laboratório oficial pendente; sem substituição presumida

- Status: Accepted
- Data: 2026-11-28

## Contexto

O material do desafio descreve um repositório vulnerável da organização. O estado atual é que o link/pacote ainda não foi localizado ou confirmado.

## Decisão

Manter o laboratório como dependência pendente. Confirmar com a organização/plataforma. Não testar sistemas da Glina, terceiros ou outras equipes. Não construir nem executar uma aplicação vulnerável substituta até confirmar formalmente que a alternativa é permitida pelo enunciado e pelas instruções da organização.

## Consequências

- Evita alegação falsa de cumprimento do laboratório.
- Outros módulos podem avançar independentemente.
- Se a organização liberar o alvo, testar somente a cópia autorizada e isolada.
- Se houver alternativa autorizada, documentar a origem, justificativa e limites.
