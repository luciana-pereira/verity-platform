# Design — Transaction Intelligence

- Status: **planned**. Nada deste documento está implementado. Limites e timeouts são valores iniciais de projeto, não medições; cada um precisa de teste antes de ser declarado efetivo.
- Requisitos: `specs/transaction-intelligence/requirements.md` (FR-TX-01 a FR-TX-15).
- Revisão integrada (2026-11-28): ADR-0016 aceito; `increaseAllowance` e `decreaseAllowance` saíram do catálogo v1 (Q-TX-2); transferência nativa para EOA distinguida de chamada com valor para contrato (Q-TX-8); contratos sintéticos autorizados só para testes futuros em Anvil local (Q-TX-4); `permit` fica para v2 (Q-TX-6). O `RuleSet` v1.0.0 nunca foi publicado; as regras foram ajustadas antes da primeira publicação e mantêm a versão 1.0.0.
- Domínio: `docs/domain/transaction-intelligence.md` (UC-TX, I-TX, AC-TX).
- Decisões: ADR-0005, ADR-0008, ADR-0010, ADR-0015, ADR-0016; `docs/architecture/decision-register.md`.
- Sequências: `docs/architecture/sequences.md` SQ-07 e SQ-10. Ameaças: `docs/security/threat-model.md` T-13 a T-17, T-28 a T-35. Regras de engenharia: `docs/delivery/engineering-rules.md` §5.

Princípios deste design:
- O resultado nunca diz que uma transação é segura. Não existe nível `SAFE`.
- Allowance, aprovação e transferência nunca são tratadas como a mesma coisa.
- Simulação descreve o estado simulado; não garante o resultado na rede real.
- Quantidades são inteiros em unidade-base; `float` é proibido em todo o fluxo.
- Nenhuma transação é transmitida para redes públicas; a demo pública não acessa Anvil (DP-08).

## 1. Rastreabilidade
| Requisito | Casos de uso | Invariantes | ADR | Critérios de aceite |
|---|---|---|---|---|
| FR-TX-01 validação de entrada | UC-TX-01 | I-TX-01, I-TX-02 | ADR-0005 | AC-TX-05, AC-TX-11 |
| FR-TX-02 só seletores suportados | UC-TX-01, UC-TX-04 | I-TX-03, I-TX-15 | ADR-0016 | AC-TX-04, AC-TX-12 |
| FR-TX-03 inteiros de unidade mínima | UC-TX-01, UC-TX-03 | I-TX-04 | ADR-0010 | AC-TX-08 |
| FR-TX-04 distinguir transferência, aprovação, operador | UC-TX-01 | I-TX-05 a I-TX-07 | — | AC-TX-01 a AC-TX-03 |
| FR-TX-05 regras determinísticas com justificativa | UC-TX-01, UC-TX-05 | I-TX-09, I-TX-14 | ADR-0008 | AC-TX-13, AC-TX-14 |
| FR-TX-06 Anvil local 31337 | UC-TX-02 | I-TX-01, I-TX-16 | ADR-0005 | AC-TX-05, AC-TX-06 |
| FR-TX-07 estática versus simulação | UC-TX-01, UC-TX-02 | I-TX-10 | ADR-0005 | AC-TX-15 |
| FR-TX-08 `SIMULATION_UNAVAILABLE` | UC-TX-02 | I-TX-11, I-TX-14 | ADR-0005 | AC-TX-07, AC-TX-16 |
| FR-TX-09 catálogo fechado e perfil de contrato | UC-TX-01, UC-TX-04 | I-TX-15 | ADR-0016 | AC-TX-12 |
| FR-TX-10 evidência por classificação | UC-TX-01, UC-TX-02 | I-TX-09 | ADR-0008 | AC-TX-13 |
| FR-TX-11 regra não avaliada não é positiva | UC-TX-01 | I-TX-14 | — | AC-TX-14 |
| FR-TX-12 antes e depois por leituras de estado | UC-TX-02 | I-TX-17 | ADR-0005 | AC-TX-17 |
| FR-TX-13 limites de recursos e serialização | UC-TX-02 | I-TX-16 | ADR-0005 | AC-TX-18 |
| FR-TX-14 demo pública sem Anvil | UC-TX-02 | I-TX-18 | ADR-0005 | AC-TX-19 |
| FR-TX-15 valor nativo para EOA versus contrato | UC-TX-01, UC-TX-02 | I-TX-19 | ADR-0016 | AC-TX-20 |

## 2. Catálogo de funções (`AbiCatalog` v1.0.0)
Cada seletor deve ser recalculado a partir da assinatura canônica (Keccak-256, 4 primeiros bytes) e conferido por vetor de teste na implementação. Os valores abaixo são os esperados.

### 2.1 Funções de ação (aceitas como transação a analisar)
| ID | Assinatura canônica | Seletor | Origem | Tipo semântico | Comprimento exato da calldata | Exige perfil para semântica |
|---|---|---|---|---|---|---|
| F-01 | `transfer(address,uint256)` | `0xa9059cbb` | ERC-20 | `TOKEN_TRANSFER` | 68 bytes | Sim |
| F-02 | `transferFrom(address,address,uint256)` | `0x23b872dd` | ERC-20 (colide com ERC-721) | `DELEGATED_TRANSFER` | 100 bytes | Sim |
| F-03 | `approve(address,uint256)` | `0x095ea7b3` | ERC-20 (colide com ERC-721) | `ALLOWANCE_SET` | 68 bytes | Sim |
| F-06 | `setApprovalForAll(address,bool)` | `0xa22cb465` | ERC-721 e ERC-1155 | `OPERATOR_APPROVAL` | 68 bytes | Não (semântica igual nos dois padrões) |
| F-07 | Sem calldata, `value > 0`, destino sem código (EOA) | — | Transferência nativa | `NATIVE_TRANSFER` | 0 bytes | Não; tipo do destino conferido (§4.1) |
| F-08 | Sem calldata, `value > 0`, destino com código (contrato) | — | Chamada com valor a contrato (executa `receive` ou `fallback`) | `VALUE_CALL_TO_CONTRACT` | 0 bytes | Não; tipo do destino conferido (§4.1) |

IDs F-04 e F-05 ficam reservados (ver §2.4) e não são reutilizados.

### 2.2 Funções de leitura (usadas só pelo simulador para medir estado)
| ID | Assinatura canônica | Seletor | Uso |
|---|---|---|---|
| R-01 | `balanceOf(address)` | `0x70a08231` | Saldo de token antes e depois |
| R-02 | `allowance(address,address)` | `0xdd62ed3e` | Allowance antes e depois |
| R-03 | `isApprovedForAll(address,address)` | `0xe985e9c5` | Aprovação de operador antes e depois |
| R-04 | `decimals()` | `0x313ce567` | Formatação, somente de contrato com perfil |

Saldo nativo é lido por `eth_getBalance`, não por função de contrato.

### 2.3 Eventos usados como evidência complementar
| Evento | Tópico 0 esperado (prefixo) |
|---|---|
| `Transfer(address,address,uint256)` | `0xddf252ad…` |
| `Approval(address,address,uint256)` | `0x8c5be1e5…` |
| `ApprovalForAll(address,address,bool)` | `0x17307eab…` |

Os tópicos completos são conferidos por vetor de teste. Eventos são evidência complementar; o estado medido por leitura prevalece (I-TX-17).

### 2.4 Fora do catálogo v1
Retornam `UNKNOWN_FUNCTION`: `increaseAllowance(address,uint256)` (`0x39509351`, antigo F-04) e `decreaseAllowance(address,uint256)` (`0xa457c2d7`, antigo F-05), extensões não padronizadas retiradas do v1 pela decisão Q-TX-2 e candidatas a v2; transferências de ERC-721 e ERC-1155 (`safeTransferFrom`, `safeBatchTransferFrom`), `permit` (EIP-2612), `multicall`, chamadas a proxies, roteadores de troca, depósitos e qualquer outra função. Assinaturas fora da cadeia (EIP-712, `permit`, Permit2) também estão fora de escopo, porque não são transações; isso é uma limitação relevante (§10).

### 2.5 Perfis de contrato (`ContractProfile`)
| Campo | Regra |
|---|---|
| `chain_id` | 31337 |
| `address` | EIP-55 |
| `standard` | `ERC20` ou `ERC721_OR_1155_OPERATOR` |
| `decimals` | Inteiro validado de 0 a 36 (somente `ERC20`) |
| `display_symbol` | Definido no catálogo, não lido do contrato (T-31) |
| `supported_functions` | Subconjunto de F-01, F-02, F-03 e F-06 |
| `fixture_ref` | Contrato sintético de teste correspondente: `source` (arquivo e compilação) e `runtime_code_hash` (Keccak-256 do código implantado) |
| `profile_id`, `profile_version` | Identificador e versão do perfil, registrados na resposta |
| `origin` | `SYNTHETIC_FIXTURE` (contrato sintético próprio, só no Anvil local) |
| `reviewed_at`, `review_valid_until` | Data da revisão e fim da validade (P-TX-14) |

Perfis são dados versionados junto com o catálogo. Não há perfis para contratos fora da rede local.

**Perfis cadastrados (2026-12-06):** só `DEMO_TOKEN_31337`, o `DemoToken` do simulador isolado (ADR-0024): rede 31337, endereço `0x5FbDB2315678afecb367f032d93f642f64180aa3` (conta 0 do Anvil, nonce 0), `ERC20`, `VDT`, 18 decimais, F-01, F-02 e F-03, origem `SYNTHETIC_FIXTURE`, fonte `apps/evm-simulator/contracts/DemoToken.sol` compilada com o solc 0.8.28 fixado no Dockerfile do simulador (`--optimize --optimize-runs 200 --evm-version cancun`), hash do código de runtime `0x0122b31d8bf9bfb9038458128ee31044b9dff4ce566bcbceca9732af571deb4d`, conferido por `eth_getCode` num Anvil real. Revisado em 2026-12-06, válido até 2027-06-04.

**Conferência do perfil (`profile_status`):**

| Estado | Condição | Perfil aplicado |
|---|---|---|
| `PROFILE_MATCHED` | Rede e endereço exatos, revisão vigente e hash do código lido igual ao do perfil | Sim |
| `PROFILE_NOT_CHECKED` | Rede e endereço exatos, revisão vigente, código não lido (análise estática) | Não; limitações `PROFILE_CODE_NOT_CHECKED` e `NO_CONTRACT_PROFILES` |
| `PROFILE_CODE_MISMATCH` | Código lido diferente do perfil (prevalece sobre os demais) | Não |
| `PROFILE_STALE` | Fora de `reviewed_at` até `review_valid_until` | Não |
| `NO_PROFILE` | Nenhum perfil para a rede e o endereço exatos | Não |

- Só `PROFILE_MATCHED` aplica o perfil. Sem perfil aplicado, a chamada segue como sem perfil: semântica não confirmada, R-TX-013, quantidades só em unidade mínima e a limitação `NO_CONTRACT_PROFILES`. A resposta traz `profile` só com `PROFILE_MATCHED`; nos demais estados, só `profile_status`.
- **Decisão de segurança (D-TX-4, 2026-12-06):** rede e endereço não bastam. No Anvil, o primeiro contrato implantado pela conta 0 sempre ocupa o endereço do DemoToken; sem o hash do código conferido, qualquer contrato nesse endereço receberia o perfil. Por isso `PROFILE_NOT_CHECKED` não aplica o perfil.
- A API principal não lê a rede 31337 (FR-TX-14): na análise estática, o DemoToken fica `PROFILE_NOT_CHECKED`, sem perfil aplicado. `PROFILE_MATCHED` e `PROFILE_CODE_MISMATCH` exigem um hash de código lido, informado ao caso de uso por quem fez a leitura; nesta versão, só os testes informam esse hash.
- O perfil é dado técnico de ABI e unidades. A resposta o marca com `legitimacy: NOT_ASSESSED`; ele não é reconhecimento (Trust), titularidade nem reputação, e não reduz nenhuma regra de risco.

## 3. Limites e timeouts
| ID | Parâmetro | Valor inicial | Origem | Teste previsto |
|---|---|---|---|---|
| P-TX-01 | Corpo máximo da requisição | 16 KiB | Proposta | 16 KiB + 1 byte recebe 413 |
| P-TX-02 | Calldata máxima aceita | 4096 bytes | Proposta | 4097 bytes gera `INPUT_INVALID` |
| P-TX-03 | Calldata de função suportada | Comprimento exato da tabela §2.1 | ADR-0016 | 1 byte a mais gera `CALLDATA_TRAILING_BYTES` |
| P-TX-04 | `value` e quantidades | Inteiro decimal de 0 a 2^256 − 1, como texto | ADR-0010 | 2^256 gera `INPUT_INVALID` |
| P-TX-05 | Limite de gás da simulação | 3 000 000 | Proposta | Transação que excede gera `SIMULATION_REVERTED` com motivo de gás |
| P-TX-06 | Timeout total da simulação | 5 s | Proposta | Nó lento gera `SIMULATION_UNAVAILABLE` (`SIMULATION_TIMEOUT`) |
| P-TX-07 | Timeout por chamada JSON-RPC | 2 s | Proposta | Chamada lenta gera `SIMULATION_UNAVAILABLE` |
| P-TX-08 | Simulações simultâneas | 1 (serializadas), fila de até 3 | Proposta | 5 pedidos simultâneos: 1 executa, 3 aguardam, 1 recebe `SIMULATOR_BUSY` |
| P-TX-09 | Limite de permissão ilimitada | `amount ≥ 2^255` (inclui `MAX_UINT256`) | Proposta | `2^255 − 1` não aciona; `2^255` aciona |
| P-TX-10 | Rate limit da análise | 30 por minuto por IP | Alinhado a P-TR-11 | 31ª recebe 429 |
| P-TX-11 | Rate limit da simulação | 5 por minuto por IP | Proposta | 6ª recebe 429 |
| P-TX-12 | Recursos do container Anvil | 1 CPU, 512 MiB de memória | Proposta (aplicar no lote de infraestrutura) | Inspeção da configuração |
| P-TX-13 | Endpoints permitidos | Somente o serviço `anvil` em `evm_net` e `127.0.0.1` em `local-dev`, por configuração | ADR-0005 | Qualquer outro endpoint é recusado |
| P-TX-14 | Validade da revisão de um `ContractProfile` | 180 dias a partir de `reviewed_at` | Proposta (2026-12-06) | Fora da validade: `PROFILE_STALE`, perfil não aplicado |

A serialização de P-TX-08 é necessária porque `evm_snapshot` e `evm_revert` atuam sobre o estado global do nó: duas simulações simultâneas interfeririam uma na outra (T-15).

## 4. Validação e decodificação
Ordem obrigatória; a primeira falha encerra a análise.

| Passo | Checagem | Falha |
|---|---|---|
| 1 | Corpo dentro de P-TX-01; schema válido | 413 ou `INPUT_INVALID` |
| 2 | `chain_id = 31337` | `CHAIN_NOT_ALLOWED` |
| 3 | `to` e `from` com 20 bytes e EIP-55 válido (ADR-0010) | `INPUT_INVALID` |
| 4 | `value` inteiro dentro de P-TX-04 | `INPUT_INVALID` |
| 5 | `data` hexadecimal com prefixo `0x`, comprimento par, até P-TX-02 | `INPUT_INVALID` |
| 6 | `data` vazio: `value > 0` gera F-07 ou F-08 conforme o tipo do destino (§4.1); `value = 0` gera `NO_OPERATION` | — |
| 7 | Seletor no catálogo | `UNKNOWN_FUNCTION` |
| 8 | Comprimento exato (P-TX-03) | `CALLDATA_TRAILING_BYTES` ou `DECODING_FAILED` |
| 9 | Codificação canônica: `address` com 12 bytes zero à esquerda, `bool` igual a 0 ou 1 | `NON_CANONICAL_ENCODING` |
| 10 | Perfil de contrato para `to` (§2.5) | `CONTRACT_PROFILE_UNKNOWN` (continua com semântica não confirmada) |

Saída da decodificação (`DecodedCall`): ID da função, nomes e valores dos parâmetros tipados, perfil usado ou ausência dele. Endereços em EIP-55; inteiros como texto decimal.

### 4.1 Tipo do destino para valor nativo (decisão Q-TX-8)
| Evidência disponível | Classificação |
|---|---|
| `to` tem `ContractProfile` | Contrato: F-08 `VALUE_CALL_TO_CONTRACT` |
| Simulação com `eth_getCode(to)` não vazio | Contrato: F-08 |
| Simulação com `eth_getCode(to)` vazio | EOA: F-07 `NATIVE_TRANSFER` |
| Análise estática sem perfil | Tipo não confirmado: R-TX-023 `NATIVE_TARGET_UNVERIFIED` (`UNDETERMINED`); a interface não afirma que é transferência simples |

Chamadas com calldata e `value > 0` continuam cobertas por R-TX-010 e, nas aprovações, por R-TX-011.

## 5. Conceitos que não podem ser confundidos
Tabela de referência em `docs/domain/transaction-intelligence.md` §2. Regras de apresentação:

| Tipo semântico | Frase obrigatória (pt-BR, adaptada por idioma) | Proibido dizer |
|---|---|---|
| `ALLOWANCE_SET` | "Autoriza `spender` a mover até `amount` do seu token no futuro. Nada é transferido agora." | "transfere", "envia" |
| `ALLOWANCE_INCREASE` (fora do v1; referência para v2) | "Aumenta em `amount` o limite que `spender` pode mover no futuro." | "transfere" |
| `ALLOWANCE_DECREASE` (fora do v1; referência para v2) | "Reduz em `amount` o limite que `spender` pode mover." | "protege", "torna seguro" |
| `OPERATOR_APPROVAL` com `true` | "Autoriza `operator` a mover todos os seus itens desta coleção, agora e no futuro." | "aprova um item" |
| `OPERATOR_APPROVAL` com `false` | "Remove a autorização de `operator` para esta coleção." | "torna seguro" |
| `TOKEN_TRANSFER` | "Move `amount` do seu saldo para `to`." | "aprova" |
| `DELEGATED_TRANSFER` | "Move `amount` de `from` para `to`, consumindo a allowance de quem envia a transação." | "aprova" |
| `NATIVE_TRANSFER` | "Envia `value` em moeda nativa para a conta `to`." | "chama contrato" |
| `VALUE_CALL_TO_CONTRACT` | "Envia `value` em moeda nativa para o contrato `to`, que executa código ao receber; os efeitos desse código não são conhecidos pela análise estática." | "transferência simples", "seguro" |
| Saldo (`balance`) | Leitura de estado; aparece só em antes e depois. | "permissão" |
| Allowance | Leitura de estado; limite atual, não movimento. | "transferência" |

Os textos finais vêm de catálogos i18n revisados (ADR-0007); a tabela define o significado que eles precisam preservar.

## 6. Regras de risco (`RuleSet` v1.2.0)

- v1.2.0 (2026-12-06, D-TX-5): com o simulador isolado ligado (`EVM_SIMULATOR_API_URL`), R-TX-002, R-TX-017, R-TX-018, R-TX-019, R-TX-020, R-TX-022 e R-TX-023 usam a evidência da simulação (§8.4). Sem evidência, cada uma fica como na v1.1.0. Com o simulador não configurado, a análise declara 1.1.0 (ou 1.0.0 sem reconhecimento).

- v1.1.0 (2026-12-06): R-TX-005 a R-TX-007 passam a ser avaliadas com o reconhecimento de contrapartes (§7). As demais regras continuam na versão 1.0.0.
- v1.0.0 preservada: sem a consulta de reconhecimento ligada, R-TX-005 a R-TX-007 ficam `NOT_EVALUATED` e a análise declara `ruleset_version` 1.0.0.
Cada regra tem identificador, versão, condição, nível, justificativa, evidência necessária e testes planejados. Níveis: `INFO`, `CAUTION`, `HIGH`, `UNDETERMINED`. Resultado de cada regra por análise: `TRIGGERED`, `NOT_TRIGGERED` ou `NOT_EVALUATED` (evidência ausente). `NOT_EVALUATED` nunca conta como resultado favorável (I-TX-14).

### 6.1 Matriz de classificação
| Regra | Versão | Condição | Nível | Justificativa | Evidência necessária | Testes planejados |
|---|---|---|---|---|---|---|
| R-TX-001 `UNLIMITED_ALLOWANCE` | 1.0.0 | F-03 com `amount ≥` P-TX-09 | `HIGH` | Spender poderá mover todo o saldo atual e futuro sem nova autorização | `STATIC_DECODE` | `MAX_UINT256`, `2^255`, `2^255 − 1` |
| R-TX-002 `ALLOWANCE_EXCEEDS_BALANCE` | 1.2.0 | F-03 com `amount` maior que o saldo atual do owner e abaixo de P-TX-09 | `CAUTION` (severidade em reavaliação, Q-TX-7) | Autorização maior que o necessário | `STATE_READ_BEFORE` (R-01) | Acima, igual e abaixo do saldo; sem simulação gera `NOT_EVALUATED` |
| R-TX-003 `OPERATOR_ALL_APPROVAL` | 1.0.0 | F-06 com `approved = true` | `HIGH` | Operador pode mover todos os itens da coleção | `STATIC_DECODE` | `true` e `false` |
| R-TX-004 `OPERATOR_APPROVAL_REMOVED` | 1.0.0 | F-06 com `approved = false` | `INFO` | Reduz permissão | `STATIC_DECODE` | `false` |
| R-TX-005 `COUNTERPARTY_UNKNOWN` | 1.1.0 | Spender, operador ou `to` de F-01/F-02 (ou destino de valor nativo) com reconhecimento `UNKNOWN`; sem `UNKNOWN` e com alguma contraparte `UNAVAILABLE`, `NOT_EVALUATED` | `CAUTION` | Contraparte não consta do registro consultado; isso não prova fraude | `RECOGNITION_LOOKUP` | `KNOWN`, `UNKNOWN` |
| R-TX-006 `COUNTERPARTY_REVOKED` | 1.1.0 | Reconhecimento `REVOKED`; sem `REVOKED` e com alguma contraparte `UNAVAILABLE`, `NOT_EVALUATED` | `HIGH` | Identidade que já foi reconhecida e foi revogada | `RECOGNITION_LOOKUP` | Entrada revogada no registro de teste |
| R-TX-007 `RECOGNITION_UNAVAILABLE` | 1.1.0 | Reconhecimento `UNAVAILABLE` | `UNDETERMINED` | Não foi possível consultar o registro | `RECOGNITION_LOOKUP` | Trust indisponível |
| R-TX-008 `TOKEN_MOVEMENT` | 1.0.0 | F-01 ou F-02 | `INFO` | Informa quanto sai e para quem | `STATIC_DECODE` | F-01, F-02 |
| R-TX-009 `THIRD_PARTY_DELEGATED_TRANSFER` | 1.0.0 | F-02 com `from` do parâmetro diferente do remetente da transação | `CAUTION` | Move tokens de outra conta usando allowance | `STATIC_DECODE` | Iguais e diferentes |
| R-TX-010 `NATIVE_VALUE_TRANSFER` | 1.0.0 | `value > 0` | `INFO` | Moeda nativa sai junto com a chamada | `STATIC_DECODE` | `0`, `1`, valor acima de 2^53 |
| R-TX-011 `UNEXPECTED_NATIVE_VALUE` | 1.0.0 | `value > 0` em F-03 ou F-06 | `CAUTION` | Aprovação não costuma exigir moeda nativa | `STATIC_DECODE` | `approve` com `value > 0` |
| R-TX-012 `UNKNOWN_FUNCTION` | 1.0.0 | Seletor fora do catálogo | `UNDETERMINED` | Comportamento desconhecido; nada é inferido | `STATIC_DECODE` | Seletor aleatório, `permit` |
| R-TX-013 `CONTRACT_PROFILE_UNKNOWN` | 1.0.0 | Seletor que exige perfil (§2.1) em `to` sem perfil | `UNDETERMINED` | Mesmo seletor tem significados diferentes em padrões diferentes (ADR-0016) | `STATIC_DECODE` | `approve` em endereço sem perfil |
| R-TX-014 `DECODING_FAILED` | 1.0.0 | Falha no passo 8 ou 9 do §4 | `UNDETERMINED` | Codificação inválida ou não canônica | `STATIC_DECODE` | Calldata curta, `bool = 2`, endereço com bytes altos |
| R-TX-015 `CALLDATA_TRAILING_BYTES` | 1.0.0 | Bytes além do comprimento exato | `CAUTION` | Dados extras podem ser lidos por implementação não padrão | `STATIC_DECODE` | 1 e 32 bytes extras |
| R-TX-016 `ZERO_ADDRESS_COUNTERPARTY` | 1.0.0 | Spender, operador ou destino igual a `0x000…000` | `CAUTION` | Tokens enviados ao endereço zero normalmente ficam inacessíveis | `STATIC_DECODE` | Endereço zero |
| R-TX-017 `SIMULATION_REVERTED` | 1.2.0 | Simulação concluída com revert | `INFO` | A transação falharia no estado simulado | `SIMULATION_RECEIPT` | Saldo insuficiente, gás acima de P-TX-05 |
| R-TX-018 `UNEXPECTED_STATE_CHANGE` | 1.2.0 | Delta medido inclui mudança não explicada pelo tipo semântico (por exemplo, saldo reduzido em `approve`) | `HIGH` | Contrato faz mais do que a função declara | `STATE_READ_BEFORE`, `STATE_READ_AFTER` | Contrato sintético com comportamento divergente |
| R-TX-019 `STATE_EVENT_MISMATCH` | 1.2.0 | Eventos emitidos não correspondem ao delta medido | `HIGH` | Eventos podem enganar carteiras e exploradores | `STATE_READ_*`, `RECEIPT_LOG` | Contrato sintético que emite evento falso |
| R-TX-020 `SIMULATION_UNAVAILABLE` | 1.2.0 | Simulação pedida e não concluída (nó indisponível, timeout, fila cheia, revert de snapshot falhou, demo pública) | `UNDETERMINED` | Sem evidência de execução; nada é inferido | Resultado do adaptador | Nó desligado, timeout, `SIMULATOR_BUSY` |
| R-TX-021 `NO_OPERATION` | 1.0.0 | `data` vazio e `value = 0` | `INFO` | Transação não faz nada além de consumir gás | `STATIC_DECODE` | `value = 0`, sem calldata |
| R-TX-022 `VALUE_TO_CONTRACT` | 1.2.0 | F-08: `value > 0` sem calldata para destino com código | `CAUTION` | O contrato executa código ao receber; o efeito não é conhecido sem simulação | `STATIC_DECODE` (perfil) ou `STATE_READ_BEFORE` (`eth_getCode`) | Destino com perfil; destino com código na fixture |
| R-TX-023 `NATIVE_TARGET_UNVERIFIED` | 1.2.0 | `value > 0` sem calldata, sem perfil e sem simulação | `UNDETERMINED` | Não é possível afirmar se o destino é conta ou contrato | `STATIC_DECODE` | Endereço sem perfil em modo estático |

Notas:
- R-TX-002, R-TX-017, R-TX-018 e R-TX-019 dependem de simulação. Em modo `STATIC`, ficam `NOT_EVALUATED` e são listadas assim na resposta.
- R-TX-018 só detecta mudanças nas contas e tokens efetivamente lidos (§8.2). Mudanças em outros contratos ou contas não são vistas.
- R-TX-022 depende de perfil ou de simulação; sem nenhum dos dois, aciona-se R-TX-023.

### 6.2 Resumo da análise
- `highest_level`: maior nível entre regras `TRIGGERED`, na ordem `INFO < CAUTION < HIGH`.
- `undetermined`: verdadeiro se alguma regra `UNDETERMINED` foi acionada ou se uma regra relevante ficou `NOT_EVALUATED`.
- Sem regra acionada: `highest_level = NONE_TRIGGERED`, com a lista de regras não avaliadas e as limitações do §10. A interface nunca traduz isso como "seguro".

### 6.3 Evidência por classificação
Cada achado (`RiskFinding`) contém:
- `rule_id`, `rule_version`, `ruleset_version`, `abi_catalog_version`;
- `outcome` (`TRIGGERED`, `NOT_TRIGGERED`, `NOT_EVALUATED`) e `level`;
- `evidence[]`: fonte (`STATIC_DECODE`, `STATE_READ_BEFORE`, `STATE_READ_AFTER`, `SIMULATION_RECEIPT`, `RECEIPT_LOG`, `RECOGNITION_LOOKUP`), campos usados com valores em unidade-base e, quando houver simulação, número do bloco do snapshot;
- `reason_code` para seleção da mensagem da Lina (ADR-0007).

### 6.4 Versionamento das regras
- Alterar condição, nível, limite ou justificativa gera nova versão da regra e do `RuleSet`.
- Versões publicadas são imutáveis; cada análise registra as versões usadas (I-TX-09).
- Publicação de `RuleSet` por `SECURITY_ANALYST` com revisão de segunda pessoa (UC-TX-05) e testes atualizados.
- Para a mesma requisição, catálogo, `RuleSet` e estado inicial do Anvil (fixture), o resultado é o mesmo. Em simulação, o estado inicial faz parte da evidência.

## 7. Integração com Trust & Identity
- `RecognitionAdapter` (ACL) chama `RecognitionQuery.lookup(chain_id, address)` para spender, operador e destinatário.
  - `address` são os 20 bytes já decodificados.
  - A consulta devolve o DTO `recognition-query-v1`, implementado em `trust/application/recognition.py` (2026-12-06).
- Mapeamento: `RECOGNIZED` → `KNOWN`; `NOT_RECOGNIZED` com `CHANNEL_REVOKED` → `REVOKED`; demais `NOT_RECOGNIZED` → `UNKNOWN`; `UNABLE_TO_CONFIRM` ou erro → `UNAVAILABLE`.
- **Q-TX-5 (decidida em 2026-12-06):** contratos e carteiras reconhecidos são exclusivamente entradas `WALLET` do registro assinado de Trust.
  - Cada entrada traz `chain_id` obrigatório e endereço normalizado em minúsculas.
  - Valem em qualquer rede aceita pela consulta, sem registro dedicado e sem fonte externa.
- **Identidade, titular e reputação:** nunca são inferidos. O único rótulo exibido é o assinado pela instituição na entrada.
- Normalização de endereço é a mesma do ADR-0010 (EIP-55 e chain ID), evitando divergência entre os contextos.
- Reconhecimento (identidade) e perfil (ABI) são independentes (ADR-0016).
- **Implementação (2026-12-06, etapa 2):**
  - `RecognitionPort` em `transaction_intelligence/application/ports.py`; a ACL `TrustRecognitionAdapter` (`application/recognition.py`) descreve o DTO de Trust por protocolos próprios e não importa Trust. A ligação é feita em `main.py`.
  - Versão de contrato diferente de `recognition-query-v1`, rede divergente na resposta ou exceção viram `UNAVAILABLE`. Entrada vencida ou ainda não vigente vira `UNKNOWN`; registro vencido ou indisponível vira `UNAVAILABLE`.
  - Cada endereço é consultado uma vez por análise. Sem contraparte (por exemplo, `NO_OPERATION`) ou com a chamada não entendida, Trust não é consultado.
  - A resposta ganha `counterparties[]` (papel, endereço, estado, rótulo só com `KNOWN` e versão do registro); `null` quando a consulta não está ligada. A limitação `WALLET_RECOGNITION_NOT_AVAILABLE` só aparece sem a consulta ou com alguma contraparte `UNAVAILABLE`.
  - A evidência das regras traz só papel e estado. O contexto da Lina recebe só papel e estado: endereço, rótulo e versão do registro ficam de fora.

## 8. Simulação em Anvil local
### 8.1 Pré-condições
- A API principal nunca conecta ao Anvil. A simulação acontece só no simulador isolado (ADR-0024), chamado pelo backend quando `EVM_SIMULATOR_API_URL` está configurada (§8.4, D-TX-5); sem ela, em qualquer ambiente, a simulação retorna `SIMULATION_UNAVAILABLE` (`SIMULATOR_NOT_CONFIGURED`) sem tentar conexão (I-TX-18, DP-08).
- Endpoint na allowlist (P-TX-13); `eth_chainId` igual a 31337 conferido antes de cada simulação.
- `from` deve ser uma conta sintética da fixture; outras contas são recusadas (`INPUT_INVALID`).

### 8.2 Passos
Sequência SQ-10.
1. Adquirir a vez na fila (P-TX-08); senão, `SIMULATOR_BUSY`.
2. `evm_snapshot` e registro do número do bloco.
3. Ler estado antes: código em `to` (`eth_getCode`, para §4.1); saldo nativo de `from` e `to`; para perfil `ERC20`, `balanceOf` de `from`, do destinatário e do `from` do parâmetro em F-02, `allowance(owner, spender)` relevante; para F-06, `isApprovedForAll(owner, operator)`.
4. Executar a transação como `from` (conta sintética desbloqueada no nó), com limite de gás P-TX-05.
5. Obter o recibo: status, gás usado e logs.
6. Ler estado depois, com as mesmas chamadas do passo 3.
7. `evm_revert` para o snapshot.
8. Conferir o revert: número do bloco e uma leitura de controle iguais ao passo 2. Divergência descarta o resultado, gera `SIMULATION_UNAVAILABLE` (`SNAPSHOT_REVERT_FAILED`), alerta operacional (QA-OB-04) e bloqueia novas simulações até o nó ser reiniciado.
9. Calcular `StateDelta` (depois − antes) com inteiros em unidade-base, comparar com o tipo semântico (R-TX-018) e com os eventos (R-TX-019).

Timeout total P-TX-06 cobre os passos 2 a 8; timeout por chamada P-TX-07. Estourar qualquer um gera `SIMULATION_UNAVAILABLE` (`SIMULATION_TIMEOUT`), seguido de tentativa de revert; se o revert não puder ser confirmado, aplica-se o tratamento do passo 8.

### 8.3 Comparação antes e depois
| Tipo semântico | Delta esperado | Delta inesperado (R-TX-018) |
|---|---|---|
| `ALLOWANCE_SET` | `allowance(owner, spender)` passa a `amount` | Qualquer mudança de saldo de token |
| `ALLOWANCE_INCREASE` (fora do v1; referência para v2) | Allowance aumenta `amount` | Qualquer mudança de saldo de token |
| `ALLOWANCE_DECREASE` (fora do v1; referência para v2) | Allowance diminui `amount` ou vai a zero conforme o contrato | Qualquer mudança de saldo |
| `OPERATOR_APPROVAL` | `isApprovedForAll` passa ao valor pedido | Qualquer mudança de saldo |
| `TOKEN_TRANSFER` | Saldo de `from` −`amount`; destinatário +`amount` | Outras mudanças de saldo ou de allowance |
| `DELEGATED_TRANSFER` | Saldo de `from` −`amount`; destinatário +`amount`; allowance do remetente −`amount` (exceto allowance ilimitada, conforme o contrato) | Outras mudanças |
| `NATIVE_TRANSFER` | Saldo nativo de `from` −(`value` + gás); `to` +`value` | Mudanças de token |
| `VALUE_CALL_TO_CONTRACT` | Saldo nativo de `from` −(`value` + gás); contrato +`value` ou valor repassado | Mudanças em tokens lidos são relatadas como efeito do código do contrato (R-TX-018) |

Saldo nativo de `from` inclui o custo de gás; o delta separa `value` e gás para não confundir.

### 8.4 Integração com o simulador isolado (D-TX-5, 2026-12-06)
A API principal não tem nó EVM. Com `simulate: true`, rede 31337 e `EVM_SIMULATOR_API_URL` configurada, o caso de uso chama a `SimulationPort`; o adaptador `infrastructure/simulator_client.py` faz `POST /api/v1/simulations` no simulador do ADR-0024 e confere a resposta `simulation-evidence-v1` (contrato completo na emenda de 2026-12-06 do ADR-0024). Só a evidência obtida pelo próprio backend é usada; o esquema do pedido de análise é fechado e recusa qualquer campo de resultado enviado pelo cliente (422).

| Dado do simulador | Evidência | Regra |
|---|---|---|
| `receipt.status` | `SIMULATION_RECEIPT` | R-TX-017: `REVERTED` aciona (`INFO`); `SUCCESS` não aciona |
| `before`/`after` (saldos de token, autorizações e saldo nativo das contas lidas), `receipt.gas_used`, `receipt.effective_gas_price` | `STATE_READ_BEFORE`, `STATE_READ_AFTER` | R-TX-018: delta esperado por tipo semântico (§8.3), com a taxa (gás × preço efetivo) descontada do remetente; qualquer outra mudança medida aciona (`HIGH`) |
| `receipt.logs` (`Transfer`, `Approval` do contrato lido) e o delta medido | `RECEIPT_LOG` | R-TX-019: os `Transfer` precisam explicar o delta de saldo de cada conta lida e cada `Approval` precisa bater com a autorização depois (`HIGH`); redução de autorização sem evento é permitida pelo ERC-20 |
| Saldo de token do remetente em `before` | `STATE_READ_BEFORE` | R-TX-002: F-03 com `amount` acima do saldo e abaixo de P-TX-09 aciona (`CAUTION`, Q-TX-7 aberta) |
| `target.code_hash` (código em `to` lido antes da execução) | `STATE_READ_BEFORE` | Conferência do perfil (§2.5: `PROFILE_MATCHED` ou `PROFILE_CODE_MISMATCH`); R-TX-022 e R-TX-023 (destino com ou sem código) |
| Falha, timeout, resposta inválida, rede diferente de 31337, cenário fora do catálogo | `SIMULATOR` | R-TX-020 aciona com o motivo; análise estática completa |

- R-TX-018, R-TX-019 e R-TX-002 só comparam quando a semântica está confirmada (perfil aplicado pelo hash do código) e todas as contas envolvidas foram lidas; senão ficam `NOT_EVALUATED`. Revert não tem delta: R-TX-018 e R-TX-019 ficam `NOT_EVALUATED`. Transferência nativa: R-TX-019 fica `NOT_EVALUATED` (não há contrato de token chamado).
- Uma simulação concluída não altera nenhuma regra estática (R-TX-001, R-TX-003, R-TX-008 e as demais) e não reduz o risco por si só. O que muda vem de evidência medida: perfil conferido pelo código, destino com ou sem código e as regras de simulação.
- Fixture divergente de teste: `DivergentToken` (perfil técnico `DIVERGENT_TOKEN_31337`) aprova e move saldo sem `Transfer` (R-TX-018 e R-TX-019) e transfere emitindo o dobro (R-TX-019). Cenários `DIVERGENT_APPROVE` e `DIVERGENT_TRANSFER_EVENT`; `APPROVE_ABOVE_BALANCE` aciona R-TX-002 no DemoToken.
- Resposta da API: `mode` `SIMULATED` e `simulation` `COMPLETED` só com evidência; `simulation_reason` com o motivo quando pedida e não concluída; `simulation_evidence` com `origin: SIMULATION`, `real_execution: false`, `on_chain_observation: false`, `state_restored: true`, recibo (status, gás, preço efetivo, taxa), separação entre valor e taxa, código do destino, mudanças por papel (`sender`, `recipient`, `spender`, `owner`, `other_account`) e eventos. Cada evidência de regra traz `origin` (`STATIC_ANALYSIS`, `TRUST_REGISTRY` ou `SIMULATION`); a consulta de transação publicada traz `origin: ON_CHAIN_OBSERVATION`. A VERITY nunca executa transação real.
- Lina: recebe o estado e o motivo da simulação, o status do recibo e contagens de mudanças e eventos. Endereços, hashes, valores da evidência e o hash local da simulação ficam de fora.

## 9. Tratamento de falhas
| Situação | Resultado |
|---|---|
| Entrada inválida (passos 1 a 5) | Rejeição com `INPUT_INVALID`, `CHAIN_NOT_ALLOWED` ou 413 |
| Seletor desconhecido | Análise com R-TX-012 `UNDETERMINED` |
| Contrato sem perfil | Análise com R-TX-013; semântica não confirmada |
| Trust indisponível | R-TX-007 `UNDETERMINED`; análise continua |
| Simulador não configurado, indisponível, timeout, fila cheia, limite, resposta inválida, rede diferente de 31337 ou cenário fora do catálogo | R-TX-020 com `simulation_reason`, modo `STATIC`, análise estática completa |
| Revert de snapshot não confirmado | R-TX-020 com `SNAPSHOT_REVERT_FAILED`, resultado descartado, simulador bloqueado até reinício |
| Transação reverte na simulação | R-TX-017, modo `SIMULATED`, sem delta |
| `decimals` ausente ou fora de 0 a 36 | Exibição em unidade-base |
| Exceção não prevista | Análise falha com erro genérico; nunca retorna resultado parcial sem marcação |

## 10. Limitações
### Análise estática
- Só interpreta as funções do catálogo v1 e só confirma semântica para contratos com perfil.
- Não sabe o que o contrato realmente executa; um contrato pode ter função com nome padrão e comportamento diferente.
- `increaseAllowance` e `decreaseAllowance` não são interpretados no v1 (Q-TX-2); um aumento de permissão por essas funções aparece apenas como `UNKNOWN_FUNCTION` (`UNDETERMINED`).
- Sem perfil e sem simulação, não distingue conta de contrato no destino de valor nativo (R-TX-023).
- Não analisa assinaturas fora da cadeia (`permit`, EIP-712, Permit2), um vetor comum de phishing.
- Não detecta proxies, `delegatecall` ou atualizações de implementação.
- Analisa somente os dados enviados pelo usuário; não garante que a carteira vá assinar os mesmos dados (T-13).

### Simulação
- Vale apenas para o estado da fixture local no momento do snapshot. A rede real pode ter outro estado, outra ordem de transações e outro bloco.
- Não reproduz front-running, MEV, mudanças de preço, oráculos ou dependência de tempo real.
- Só mede as contas e tokens lidos no §8.2; efeitos em outros contratos não aparecem.
- Contrato pode se comportar diferente quando detecta ambiente de teste.
- Simulação concluída não garante o resultado real e nunca é apresentada como garantia.

## 11. API (esboço; contrato completo no Lote 8)
| Método e rota | Caso de uso | Autenticação |
|---|---|---|
| `POST /api/v1/transactions/analyses` com `simulate` opcional | UC-TX-01, UC-TX-02 | Pública, P-TX-10 e P-TX-11 |
| `GET /api/v1/transactions/analyses/{analysis_id}` | UC-TX-06 | Quem tem o identificador |
| `GET /api/v1/transactions/catalog` | UC-TX-04 | Pública |
| `GET /api/v1/transactions/state?chain_id&token&owner&spender` | UC-TX-03 | Pública, apenas fixture local |
| `POST /api/v1/admin/transactions/rulesets` | UC-TX-05 | `SECURITY_ANALYST` com revisão |

## 12. Testes planejados
| Grupo | Casos | Critérios |
|---|---|---|
| Vetores de seletor e tópico | Recalcular F-01, F-02, F-03, F-06, R-01 a R-04 e eventos; conferir que os seletores de `increaseAllowance` e `decreaseAllowance` retornam `UNKNOWN_FUNCTION` | AC-TX-12 |
| Validação | Cada passo 1 a 9 do §4 com caso válido e inválido | AC-TX-05, AC-TX-11 |
| Precisão | Valores 0, 1, 2^53 + 1, 2^255 − 1, 2^255, 2^256 − 1 sem `float` | AC-TX-08 |
| Semântica | `transfer` versus `approve` com o mesmo valor; F-06 `true` e `false`; `increaseAllowance` e `decreaseAllowance` retornam `UNKNOWN_FUNCTION` | AC-TX-01 a AC-TX-04 |
| Valor nativo | EOA, contrato com perfil, contrato detectado por código na simulação, destino sem perfil em modo estático | AC-TX-20 |
| Regras | Um caso que aciona e outro que não aciona cada R-TX; casos `NOT_EVALUATED` em modo estático | AC-TX-13, AC-TX-14 |
| Perfil | `approve` em contrato com e sem perfil | AC-TX-12 |
| Reconhecimento | `KNOWN`, `UNKNOWN`, `REVOKED`, `UNAVAILABLE` | AC-TX-09 |
| Simulação | Snapshot revertido; delta esperado por tipo; revert de transação; gás acima do limite | AC-TX-06, AC-TX-17 |
| Falhas | Nó desligado, timeout, fila cheia, revert de snapshot falho, demo pública | AC-TX-07, AC-TX-16, AC-TX-18, AC-TX-19 |
| Contratos sintéticos divergentes | `approve` que também move saldo; evento falso | AC-TX-17 (dependem de fixture Solidity aprovada futuramente) |
| Allowlist | Endpoint externo e chain ID diferente | AC-TX-05 |

Métricas de verdadeiro e falso positivo e negativo seguem `docs/testing/test-strategy.md`, com conjunto sintético descrito.

## 13. Riscos residuais
- Phishing por assinaturas fora da cadeia não é coberto (`permit`, EIP-712).
- Contratos maliciosos podem enganar a análise estática; só a simulação com perfil e leituras amplas reduz isso, e mesmo assim parcialmente.
- A simulação não reflete a rede real.
- O usuário pode analisar uma calldata e assinar outra.
- Cobertura pequena do catálogo pode levar o usuário a ver muitos `UNKNOWN_FUNCTION`.

## 14. Questões abertas
- **Q-TX-1 (decidida):** ADR-0016 aceito.
- **Q-TX-2 (decidida):** `increaseAllowance` e `decreaseAllowance` fora do catálogo v1; retornam `UNKNOWN_FUNCTION`.
- **Q-TX-3:** aprovar os valores propostos P-TX-01, P-TX-02, P-TX-05 a P-TX-09, P-TX-11 e P-TX-12.
- **Q-TX-4 (decidida):** contratos Solidity sintéticos autorizados somente para testes futuros em Anvil local (token ERC-20, coleção com operador, contratos divergentes para R-TX-018 e R-TX-019, contrato receptor de valor para R-TX-022). Nenhum contrato é criado nesta etapa.
- **Q-TX-5 (decidida em 2026-12-06):** uso das entradas `WALLET` de Trust no MVP (§7).
- **Q-TX-6 (decidida):** análise de mensagens `permit` (EIP-2612) fica para o catálogo v2.
- **Q-TX-7 (aberta):** reavaliar a severidade de R-TX-002 `ALLOWANCE_EXCEEDS_BALANCE`. Análise na revisão integrada: aprovações acima do saldo atual são comuns e o caso ilimitado já é coberto por R-TX-001 (`HIGH`); recomenda-se `INFO`, com texto explicando a exposição a saldos futuros. Até a decisão, o nível permanece `CAUTION`.
- **Q-TX-8 (decidida):** transferência nativa para EOA (F-07) é distinta de chamada com valor a contrato (F-08), com R-TX-022 e R-TX-023.
