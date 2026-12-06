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

## Nota — 2026-12-06 (escopo de perfis e reconhecimento)
Decisões aprovadas pela responsável, sem alterar o catálogo fechado:
- **Perfis de contratos públicos:** ficam fora do escopo atual. Nenhum perfil de Ethereum, Polygon PoS, BNB Smart Chain, Arbitrum One ou Base é cadastrado.
- **Primeiro perfil:** só o do `DemoToken` do simulador isolado (ADR-0024), na rede local 31337, a ser implementado numa etapa própria.
- **Reconhecimento (Q-TX-5):** a fonte única são as entradas `WALLET` do registro institucional assinado, consultadas pela `RecognitionQuery` de Trust. Nenhuma lista externa, reputação ou inferência de titular.
- **Separação mantida:** perfil (ABI, Transaction Intelligence) e reconhecimento (identidade, Trust) continuam independentes. A integração usa porta, ACL e composição em `main.py`.
- **Versão das regras:** se avaliar o reconhecimento alterar o resultado das regras (R-TX-005 a R-TX-007), o RuleSet passa a 1.1.0. A versão 1.0.0 permanece imutável.

## Nota — 2026-12-06 (primeiro perfil: DemoToken na rede 31337)
Implementação do primeiro `ContractProfile`, sem alterar o catálogo de funções (continua 1.0.0) nem as regras:
- **Perfil:** `DEMO_TOKEN_31337` v1.0.0, o `DemoToken` do simulador isolado (ADR-0024). Rede 31337, endereço exato, `ERC20`, `VDT`, 18 decimais, origem `SYNTHETIC_FIXTURE`, fonte e compilação registradas, hash do código de runtime, revisão em 2026-12-06 com validade de 180 dias (P-TX-14).
- **Conferência:** correspondência exata de rede e endereço. Estados `PROFILE_MATCHED`, `PROFILE_NOT_CHECKED`, `PROFILE_CODE_MISMATCH`, `PROFILE_STALE` e `NO_PROFILE` (design §2.5). Só `PROFILE_MATCHED` (rede, endereço e hash do código conferidos, revisão vigente) aplica o perfil.
- **Análise estática:** a API principal não lê a rede local (FR-TX-14); o DemoToken fica `PROFILE_NOT_CHECKED`, **sem** perfil aplicado: semântica não confirmada, quantidades em unidades mínimas e as limitações `PROFILE_CODE_NOT_CHECKED` e `NO_CONTRACT_PROFILES`.
- **Decisão de segurança:** rede e endereço não provam o contrato. No Anvil, o primeiro contrato implantado pela conta 0 sempre ocupa o endereço do DemoToken; só o hash do código distingue o DemoToken de outro contrato no mesmo endereço. O hash registrado é conferido por teste do simulador com Anvil real.
- **Separação mantida:** perfil técnico não é legitimidade (`legitimacy: NOT_ASSESSED`) nem reconhecimento em Trust. A Lina recebe o estado e, só com `PROFILE_MATCHED`, padrão, símbolo, origem e se o código foi conferido.
- **Fora do escopo:** perfis de contratos públicos, proxies e EIP-7702.
