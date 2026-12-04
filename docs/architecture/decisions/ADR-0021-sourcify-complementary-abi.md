# ADR-0021: Sourcify v2 como fonte complementar de ABI
- Status: Accepted (2026-12-04, pela responsável pelo produto, com a implementação descrita em "Implementação"). Histórico: Proposed (proposta preparada por decisão D4 de 2026-12-02; dependia do ADR-0020 e da emenda do ADR-0005, ambos aceitos)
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

## Implementação (2026-12-04)
**Dependências conferidas:**
- ADR-0020 `Accepted`.
- Emenda D3 do ADR-0005 aprovada. O item 4 permite a leitura de armazenamento (`eth_getStorageAt`), e o item 9 remete a este ADR.
- Nota D4 do ADR-0016.

**API usada** (OpenAPI oficial v2.1.0, consultado em 2026-12-04). Q-SRC-1 respondida:
- **Endpoint:** só `GET https://sourcify.dev/server/v2/contract/{chainId}/{address}?fields=abi,runtimeBytecode.onchainBytecode`.
- **Campos base usados**, sempre presentes: `match`, `creationMatch`, `runtimeMatch` (`exact_match`, `match` ou `null`), `chainId` e `address`.
- **Nunca usados:** `fields=all`, `omit`, a API v1 nem o 4byte.
- **Códigos de resposta:**
  - 200 com o contrato;
  - 404 para contrato não verificado;
  - 429 e 5xx com espera, respeitando `Retry-After`;
  - 400 e outros como resposta inválida.
- **Uso justo**, conforme a descrição oficial: `User-Agent` `VERITY-transaction-intelligence/1.0 (+https://github.com/luciana-pereira/verity-platform)`, sem varredura e com respostas reaproveitadas pelo cache.

**Validação antes de usar a ABI:**
1. A rede e o endereço devolvidos precisam ser os consultados.
2. É preciso haver correspondência do runtime (`runtimeMatch` diferente de `null`). Sem ela, a correspondência é insuficiente.
3. O keccak-256 de `runtimeBytecode.onchainBytecode` precisa ser igual ao do código lido pela VERITY na rede (`eth_getCode`).
4. A ABI precisa estar bem formada (tamanhos, nomes, tipos), senão é recusada inteira.
5. A decodificação só vale se, para o seletor, houver uma única função com tipos estáticos suportados (`address`, `bool`, `uintN`, `intN`, `bytesN`), comprimento exato e codificação canônica de cada palavra.

O nível é exibido como informado: `match` nunca vira `exact_match`.

**Proxies:**
- Os três slots EIP-1967 (implementação, beacon e administrador) são lidos pelo adaptador RPC existente. Nenhum segundo cliente foi criado.
- A ABI da implementação é consultada só se o seletor não estiver na ABI do contrato (ou se o contrato não estiver verificado) e se o slot de implementação tiver um endereço válido, não zero, com código.
- Beacon não é resolvido, porque exigiria uma chamada ao contrato beacon: o resultado é `BEACON_PROXY_NOT_RESOLVED` e `IMPLEMENTATION_NOT_DETERMINED`.
- Slot vazio não diz nada sobre segurança.

**Cache:**
- Só em memória, por (rede, endereço, keccak-256 do bytecode), no máximo 512 entradas.
- TTL configurável por `SOURCIFY_CACHE_TTL_SECONDS` (padrão 6 h). "Não verificado" fica no máximo 10 min.
- Respostas inválidas ou inconsistentes não entram.
- Consultas simultâneas da mesma chave fazem um único pedido.
- Bytecode novo invalida a entrada, porque a chave muda.

**Integração:**
- A etapa roda só na consulta de transações publicadas (`POST /api/v1/transactions/lookups`), depois da análise determinística e dentro do prazo restante da consulta (ADR-0020).
- O resultado vai no campo `external_decoding`, sempre rotulado `EXTERNAL_SOURCE_SOURCIFY`, auxiliar e com `EXTERNAL_ABI_NOT_PROOF_OF_LEGITIMACY`.
- Divergência com o catálogo descarta a decodificação auxiliar (`EXTERNAL_ABI_DIVERGES_FROM_CATALOG`).
- `analysis` (risco, nível, motivos, decodificação do catálogo) fica idêntica com ou sem Sourcify. Isso é coberto por teste.

**Configuração:** `SOURCIFY_ENABLED` (padrão `false`) e `SOURCIFY_CACHE_TTL_SECONDS`. Não há segredo.

**Arquivos:**
- `transaction_intelligence/domain/external_abi.py`;
- `application/external_abi.py`;
- `application/ports.py`, com `ContractAbiSourcePort` e `read_contract_state`;
- `infrastructure/sourcify.py`;
- `infrastructure/evm_rpc.py`, com `eth_getStorageAt` e o GET fixado;
- frontend `ExternalAbiPanel.tsx`.

**Limitações:**
- Parâmetros dinâmicos ou compostos (`bytes`, `string`, arrays, tuplas) não são interpretados, e a decodificação fica parcial.
- Só proxies EIP-1967 de implementação direta são resolvidos.
- A análise estática (`/analyses`) não consulta o Sourcify.
- Cache, breaker e limites valem por processo.
