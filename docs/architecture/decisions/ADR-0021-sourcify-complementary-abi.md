# ADR-0021: Sourcify v2 como fonte complementar de ABI
- Status: Proposed (proposta preparada por decisão D4 de 2026-12-02; depende do ADR-0020 e da emenda do ADR-0005)
- Data: 2026-12-02

## Contexto
O ADR-0016 fixa um catálogo fechado de funções e proíbe inferir o padrão do contrato pelo seletor de 4 bytes. Para contratos em redes reais, uma ABI publicada e verificada ajuda a mostrar os nomes e os tipos dos parâmetros. O Sourcify mantém contratos verificados por código-fonte, com níveis de correspondência do bytecode.

## Decisão
1. **Complementar, nunca substituto.** O catálogo do ADR-0016 e os perfis de contrato continuam sendo a única base das regras de risco e da semântica (quantidade versus `tokenId`, padrão do token). A ABI externa serve só para a **decodificação auxiliar** exibida ao usuário.
2. **Rotulagem.** Toda decodificação por ABI externa é marcada como "fonte externa: Sourcify", com a rede, o endereço, o nível de correspondência informado pela fonte e o horário da consulta. Contrato não verificado ou fonte indisponível resulta em decodificação parcial ou inconclusiva, nunca em suposição.
3. **Não é prova de legitimidade.** Código verificado diz que o código-fonte publicado corresponde ao bytecode; não diz que o contrato é seguro, que pertence a uma instituição ou que o spender é confiável.
4. **Seletor sem ABI confiável** continua sem identificação de função (`UNKNOWN_FUNCTION`), e a análise declara decodificação parcial.
5. **Proxies.** Quando aplicável, ler os slots definidos pelo EIP-1967 (implementação, beacon e administrador) por RPC somente leitura e consultar a ABI da implementação. Não presumir que todo proxy segue o EIP-1967; sem slot válido, declarar que a implementação não foi determinada.
6. **Validação da resposta.** A resposta é validada por esquema e por tamanho; a ABI só é usada se decodificar a calldata de forma consistente. Divergência entre ABI e calldata é registrada como limitação.
7. **Cache** da ABI por (rede, endereço, hash do bytecode), com TTL próprio; invalidação quando o bytecode mudar.
8. **Operação.** Cliente de saída restrito do ADR-0020 (allowlist, timeout, circuit breaker, limite de taxa). Os dados enviados são só rede e endereço públicos. Os endpoints e os campos da API v2 devem ser conferidos na documentação oficial vigente antes de implementar; esta proposta não fixa caminhos.
9. **Testes** usam respostas gravadas e o Anvil; nada vai ao serviço real no CI.

## Alternativas descartadas
- Base pública de assinaturas de funções: ambiguidade de colisões (já descartada no ADR-0016).
- Inferir o padrão por chamadas de introspecção: contratos maliciosos respondem o que quiserem.

## Consequências
- Mais cobertura de decodificação, sem ampliar a alegação de segurança.
- Dependência de um serviço público com limites e disponibilidade próprios, tratados como incerteza explícita.
