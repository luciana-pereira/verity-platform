# ADR-0016: Catálogo fechado de funções e semântica condicionada ao perfil do contrato
- Status: Accepted (aprovado na revisão integrada, 2026-11-28; antes Proposed no Lote 4)
- Data: 2026-11-28
## Contexto
O seletor de 4 bytes identifica a assinatura da função, não o padrão do contrato. `approve(address,uint256)` (`0x095ea7b3`) e `transferFrom(address,address,uint256)` (`0x23b872dd`) têm o mesmo seletor em ERC-20 e ERC-721: no primeiro o `uint256` é quantidade, no segundo é `tokenId`. `setApprovalForAll(address,bool)` (`0xa22cb465`) é compartilhado por ERC-721 e ERC-1155. Qualquer contrato pode implementar uma função com esse nome e comportamento diferente. Declarar suporte "a ERC-20" ou "a contratos EVM" seria uma alegação falsa.
## Decisão
- Transaction Intelligence suporta somente as funções listadas no `AbiCatalog` versionado (`specs/transaction-intelligence/design.md` §2). Seletores fora do catálogo retornam `UNKNOWN_FUNCTION`, sem inferência.
- A **interpretação semântica** (quantidade versus `tokenId`, padrão do token, `decimals`) só é afirmada quando o contrato de destino tem um `ContractProfile` registrado no catálogo, para contratos sintéticos conhecidos na rede local.
- Seletor conhecido em contrato sem perfil: os parâmetros são decodificados por tipo, mas a semântica é marcada como não confirmada (`CONTRACT_PROFILE_UNKNOWN`), com nível `UNDETERMINED`.
- O perfil de contrato (dado técnico de ABI, pertencente a Transaction Intelligence) é distinto do reconhecimento de identidade (Trust & Identity, `RecognitionQuery`). Um contrato pode ter perfil e não ser reconhecido, ou o contrário.
## Alternativas descartadas
- Inferir o padrão pelo seletor ou por chamadas de introspecção (`supportsInterface`): contratos maliciosos podem responder o que quiserem.
- Base pública de assinaturas de funções: introduz dependência externa e ambiguidade de colisões.
## Consequências
- Cobertura deliberadamente pequena e verificável; cada nova função exige nova versão do catálogo, regras e testes.
- Mensagens precisam explicar quando a interpretação não foi confirmada.
- Contratos sintéticos de teste (perfis) dependem de tarefa futura aprovada para `contracts/`.

## Nota — 2026-12-02 (decisão D4: ABI externa como evidência adicional)
Esta nota acrescenta uma regra sem alterar o catálogo fechado. Uma ABI obtida de fonte externa (Sourcify, ADR-0021) pode ser mostrada como **decodificação auxiliar**, rotulada como fonte externa, e nunca amplia o catálogo, nunca confirma o padrão do contrato (a semântica continua exigindo `ContractProfile`) e nunca é prova de legitimidade. Seletor fora do catálogo continua `UNKNOWN_FUNCTION` para as regras de risco.

## Nota — 2026-12-04 (implementação do ADR-0021)
A decodificação auxiliar por ABI do Sourcify foi implementada sem alterar este catálogo:
- **Escopo:** ela só aparece em `external_decoding` da consulta de transações publicadas.
- **Divergência:** havendo divergência, prevalece o catálogo.
- **Seletor fora do catálogo:** continua `UNKNOWN_FUNCTION` na análise e nas regras de risco, mesmo quando a ABI externa o descreve.
- **Perfis:** a semântica (quantidade ou `tokenId`, padrão do token) continua exigindo `ContractProfile`.
