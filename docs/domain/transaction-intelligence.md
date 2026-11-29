# Domínio — Transaction Intelligence

- Status: **planned**. Nenhum elemento deste documento está implementado.
- Referências: `docs/architecture/blueprint.md` §6, ADR-0005, ADR-0008, ADR-0010, ADR-0015, ADR-0016, `specs/transaction-intelligence/requirements.md` (FR-TX-01 a FR-TX-15), `docs/delivery/engineering-rules.md` §5, `docs/architecture/context-map.md`.
- Revisão integrada (2026-11-28): ADR-0016 aceito; catálogo v1 sem `increaseAllowance`/`decreaseAllowance`; distinção entre valor nativo para EOA e para contrato (I-TX-19, AC-TX-20).
- Catálogo de funções, perfis de contrato, limites, regras de risco (R-TX-001 a R-TX-021) e simulação: `specs/transaction-intelligence/design.md`.
- Atualizado em 2026-11-28 (Lote 4): catálogo fechado, perfil de contrato, resultado `NOT_EVALUATED`, reconhecimento `REVOKED` e invariantes I-TX-14 a I-TX-18.

## 1. Objetivo e limites
**Objetivo:** explicar, em linguagem simples e com justificativa, o que uma transação EVM sintética pede para o usuário autorizar, antes da assinatura.

**Dentro do contexto:** validação da requisição, decodificação de funções suportadas, análise de permissões, regras de risco determinísticas e simulação em Anvil local com estado antes e depois.

**Fora do contexto:** assinar ou enviar transações, custodiar chaves ou fundos, usar redes públicas, cotar preços, recomendar investimentos e decidir com LLM (ADR-0008).

## 2. Linguagem ubíqua
| Termo | Significado |
|---|---|
| Requisição de transação | `chain_id`, `from`, `to`, `value`, `data` (calldata) recebidos para análise. |
| Selector | 4 primeiros bytes da calldata; identifica a função. |
| Função suportada | Função com ABI conhecida e versionada no catálogo; as demais são `UNKNOWN_FUNCTION`. |
| Owner | Conta dona dos ativos. |
| Spender | Conta autorizada a movimentar tokens ERC-20 do owner até um limite. |
| Operador | Conta autorizada a movimentar todos os itens de uma coleção (ERC-721/1155) do owner. |
| Unidade mínima | Inteiro na menor unidade do ativo (wei, unidade base do token). |
| Decimals | Casas decimais declaradas pelo token, usadas só para exibição. |
| Decodificação estática | Interpretação da calldata sem executar nada. |
| Simulação | Execução em Anvil local sob snapshot, revertida ao final. |
| Delta de estado | Diferença de saldo e allowance entre antes e depois da simulação. |
| Regra de risco | Condição determinística versionada que gera um achado com justificativa. |
| Achado de risco | Resultado de uma regra acionada: nível, motivo e evidência. |
| Reconhecimento da contraparte | Se `to`, spender ou operador consta como reconhecido em Trust & Identity. |

### Saldo, allowance, aprovação e transferência
Estas palavras não são sinônimos e a interface nunca deve trocá-las.

| Conceito | Natureza | O que muda | Move ativos? |
|---|---|---|---|
| Saldo (`balanceOf`) | Estado (leitura) | Nada | Não |
| Allowance (`allowance(owner, spender)`) | Estado (leitura) | Nada | Não |
| Aprovação (`approve(spender, amount)`) | Ação | Define o allowance do spender | Não. Permite movimentação futura pelo spender |
| Aumento de aprovação (`increaseAllowance(spender, amount)`, extensão não padronizada; fora do catálogo v1) | Ação | Soma `amount` ao allowance | Não |
| Redução de aprovação (`decreaseAllowance(spender, amount)`, extensão não padronizada; fora do catálogo v1) | Ação | Subtrai `amount` do allowance | Não |
| Chamada com valor a contrato (`value > 0` para destino com código) | Ação | Move moeda nativa e executa o código do contrato | Sim, e pode ter outros efeitos desconhecidos |
| Aprovação para operador (`setApprovalForAll(operator, true)`) | Ação | Autoriza o operador sobre todos os itens da coleção | Não. Permite movimentação futura de todos os itens |
| Transferência (`transfer(to, amount)`) | Ação | Reduz saldo do remetente e aumenta o do destinatário | Sim |
| Transferência delegada (`transferFrom(from, to, amount)`) | Ação | Move saldo e consome allowance | Sim |
| Valor nativo (`value`) | Parte da transação | Move moeda nativa junto com a chamada | Sim, se maior que zero |

`approve(MAX_UINT256)` é uma permissão ilimitada: os ativos ainda não saíram, mas o spender poderá movê-los no futuro sem nova autorização.

## 3. Entidades e Value Objects
**Value Objects**
- `ChainId` (aceita somente 31337 no MVP), `Address` (20 bytes, EIP-55 obrigatório na entrada), `Calldata` (bytes com limite de tamanho), `Selector`.
- `TokenAmount` (inteiro de 0 a 2^256 − 1; nunca `float`), `NativeAmount` (wei), `Decimals` (inteiro validado).
- `SupportedFunction`: ações F-01, F-02, F-03, F-06, F-07 e F-08 (`TRANSFER`, `TRANSFER_FROM`, `APPROVE`, `SET_APPROVAL_FOR_ALL`, `NATIVE_TRANSFER`, `VALUE_CALL_TO_CONTRACT`) e leituras R-01 a R-04 (`BALANCE_OF`, `ALLOWANCE`, `IS_APPROVED_FOR_ALL`, `DECIMALS`), conforme `specs/transaction-intelligence/design.md` §2. `INCREASE_ALLOWANCE` e `DECREASE_ALLOWANCE` saíram do catálogo v1 (Q-TX-2; IDs F-04 e F-05 reservados).
- `SemanticKind` (`TOKEN_TRANSFER`, `DELEGATED_TRANSFER`, `ALLOWANCE_SET`, `OPERATOR_APPROVAL`, `NATIVE_TRANSFER`, `VALUE_CALL_TO_CONTRACT`; `ALLOWANCE_INCREASE` e `ALLOWANCE_DECREASE` reservados para v2).
- `DecodedCall` (função, parâmetros tipados, perfil usado ou ausente, semântica confirmada ou não).
- `ContractProfile` (`chain_id`, endereço, padrão, `decimals`, símbolo do catálogo, funções suportadas, referência de fixture), ADR-0016.
- `RuleOutcome` (`TRIGGERED`, `NOT_TRIGGERED`, `NOT_EVALUATED`), `EvidenceItem` (fonte, campos, valores em unidade-base, bloco do snapshot).
- `Permission` (`kind` = `TOKEN_ALLOWANCE` ou `OPERATOR_ALL`, token, owner, beneficiário, quantidade ou "todos", `is_unlimited`).
- `CounterpartyRecognition` (`KNOWN`, `UNKNOWN`, `REVOKED`, `UNAVAILABLE`).
- `RiskRuleRef` (`rule_id`, `rule_version`), `RiskFinding` (regra, nível, `reason_code`, campos de evidência), `RiskLevel` (`INFO`, `CAUTION`, `HIGH`, `UNDETERMINED`). Não existe nível "seguro".
- `AnalysisMode` (`STATIC`, `SIMULATED`), `SimulationOutcome` (`COMPLETED`, `REVERTED`, `UNAVAILABLE`), `StateDelta` (lista de mudanças de saldo e allowance por conta e token, em unidades mínimas).

**Entidades**
- `RiskRule`: regra individual dentro de um `RuleSet`, identificada por `rule_id`.

## 4. Agregados e Aggregate Roots
| Agregado | Root | Conteúdo | Fronteira de consistência |
|---|---|---|---|
| Análise | `TransactionAnalysis` | Requisição validada, `DecodedCall`, permissões, achados, `SimulationOutcome`, versão do `RuleSet` e do catálogo de ABI | Imutável após concluída; resultado reproduzível |
| Conjunto de regras | `RuleSet` | Regras versionadas | Versão publicada não muda; alteração gera nova versão |
| Catálogo de ABI | `AbiCatalog` | Selectors e ABIs suportados e `ContractProfile`, versionados | Selector mapeia para uma única assinatura; semântica só com perfil (ADR-0016) |

## 5. Invariantes de negócio
- **I-TX-01:** `chain_id` diferente de 31337 é rejeitado antes de qualquer análise (`CHAIN_NOT_ALLOWED`).
- **I-TX-02:** endereço com checksum inválido é rejeitado; não há correção automática.
- **I-TX-03:** selector fora do catálogo resulta em `UNKNOWN_FUNCTION`, nível `UNDETERMINED` e nenhum parâmetro inventado.
- **I-TX-04:** valores são inteiros de unidade mínima em todo o domínio. Formatação com `decimals` ocorre só na apresentação; sem `decimals` válido, exibir a unidade mínima.
- **I-TX-05:** `approve` e `setApprovalForAll` geram `Permission` e nunca são descritos como transferência. O `StateDelta` esperado de uma aprovação altera allowance, não saldo.
- **I-TX-06:** `approve` com `MAX_UINT256` (ou acima de limite configurado, P-TX-09) marca `is_unlimited` e aciona achado `UNLIMITED_ALLOWANCE`.
- **I-TX-07:** `setApprovalForAll(…, true)` aciona `OPERATOR_ALL_APPROVAL` com nível `HIGH`.
- **I-TX-08:** contraparte com reconhecimento `UNAVAILABLE` nunca é tratada como `KNOWN`.
- **I-TX-09:** a mesma requisição, catálogo e `RuleSet` produzem os mesmos achados.
- **I-TX-10:** toda análise informa `AnalysisMode`. Só é `SIMULATED` se a simulação terminou com snapshot revertido.
- **I-TX-11:** falha, timeout ou indisponibilidade do nó resulta em `SIMULATION_UNAVAILABLE`, mantendo a análise como `STATIC`. Nenhum delta é inferido.
- **I-TX-12:** ausência de achados é descrita como "nenhuma regra acionada", com as limitações, e nunca como "transação segura".
- **I-TX-13:** `value` maior que zero gera achado de movimentação de moeda nativa, independentemente da função.
- **I-TX-14:** regra sem a evidência necessária fica `NOT_EVALUATED`, aparece na resposta e nunca conta como resultado favorável. Não existe nível nem texto "seguro".
- **I-TX-15:** semântica de função com seletor compartilhado entre padrões (`approve`, `transferFrom`) só é afirmada para contrato com `ContractProfile`; sem perfil, a semântica é marcada como não confirmada (ADR-0016).
- **I-TX-16:** simulações são serializadas no nó; uma por vez, com limite de gás e timeouts (P-TX-05 a P-TX-08).
- **I-TX-17:** o delta de estado vem de leituras antes e depois; eventos do recibo são evidência complementar e divergência entre eles é achado.
- **I-TX-18:** em `demo-public` não há conexão com Anvil; toda simulação retorna `SIMULATION_UNAVAILABLE`.
- **I-TX-19:** valor nativo sem calldata só é descrito como transferência para conta (`NATIVE_TRANSFER`) quando o destino é comprovadamente EOA; destino com código é `VALUE_CALL_TO_CONTRACT`; sem evidência do tipo, o resultado é `NATIVE_TARGET_UNVERIFIED` (revisão integrada, Q-TX-8).

## 6. Domain Services
- `CallDecoder`: decodifica calldata usando `AbiCatalog` e `AbiCodecPort`.
- `PermissionAnalyzer`: deriva `Permission` de `DecodedCall`.
- `RiskEvaluator`: aplica o `RuleSet` à análise e retorna `RiskFinding` com justificativa.
- `StateDeltaCalculator`: compara leituras antes e depois da simulação.

## 7. Repositories e Ports
| Port | Tipo | Responsabilidade |
|---|---|---|
| `EvmNodePort` | Saída (ACL) | Snapshot, execução, leitura de saldo e allowance, revert. Adaptador Anvil com allowlist de endpoint e chain ID |
| `AbiCodecPort` | Saída | Codificação e decodificação ABI |
| `RecognitionPort` | Saída (ACL) | Consulta `RecognitionQuery` de Trust e traduz para `CounterpartyRecognition` |
| `RuleSetRepository`, `AbiCatalogRepository` | Repositório | Versões publicadas |
| `AnalysisRepository` | Repositório | Guardar análises de dados sintéticos para evidência; opcional no MVP |
| `ClockPort`, `AuditPort`, `EventPublisherPort` | Saída (Shared Kernel) | |

## 8. Domain Events
| Evento | Dados mínimos |
|---|---|
| `TransactionAnalyzed` | `analysis_id`, `mode`, `function`, níveis e `reason_codes`, `ruleset_version`, `abi_catalog_version` |
| `RuleSetPublished` | `ruleset_version`, hash, autor |

Classificação do Lote 7 (Q-INT-2): `TransactionAnalyzed` é contador agregado por modo, função, nível e dia, sem registro individual; `RuleSetPublished` é registro local de auditoria. Nenhum evento de Transaction Intelligence é publicado pela outbox no MVP.

## 9. Casos de uso
| ID | Caso de uso | Ator | Requisitos |
|---|---|---|---|
| UC-TX-01 | Analisar transação (estática) | Usuário | FR-TX-01 a 05, FR-TX-07 |
| UC-TX-02 | Simular transação em Anvil local | Usuário | FR-TX-06 a 08 |
| UC-TX-03 | Consultar saldo e allowance sintéticos | Usuário | FR-TX-04 |
| UC-TX-04 | Listar funções suportadas | Qualquer cliente | FR-TX-02 |
| UC-TX-05 | Publicar nova versão do `RuleSet` | `SECURITY_ANALYST` | FR-TX-05 |
| UC-TX-06 | Consultar análise registrada | Usuário com o `analysis_id` | |

## 10. Regras de autorização
- UC-TX-01 a UC-TX-04: públicos, com rate limiting. UC-TX-02 tem limite mais estrito por consumir o nó local.
- UC-TX-05: `SECURITY_ANALYST`, com revisão por segunda pessoa desejável; auditado.
- Nenhum caso de uso aceita chave privada ou assinatura de usuário.

## 11. Tratamento de falhas
| Situação | Resultado |
|---|---|
| Chain ID não permitido | Rejeição `CHAIN_NOT_ALLOWED` |
| Endpoint fora da allowlist | Adaptador recusa a conexão; erro de configuração, sem fallback |
| Endereço ou calldata inválidos, payload acima do limite | Rejeição de entrada (`INPUT_INVALID`) |
| Selector desconhecido | `UNKNOWN_FUNCTION`, nível `UNDETERMINED` |
| Decodificação falha para selector conhecido | `DECODING_FAILED`, nível `UNDETERMINED` |
| Trust indisponível | `CounterpartyRecognition = UNAVAILABLE`, achado `RECOGNITION_UNAVAILABLE` |
| Nó indisponível ou timeout | `SIMULATION_UNAVAILABLE`, modo `STATIC` |
| Simulação reverte | `SimulationOutcome = REVERTED` com motivo, sem delta |
| Falha ao reverter snapshot | Resultado descartado, `SIMULATION_UNAVAILABLE` (`SNAPSHOT_REVERT_FAILED`), alerta operacional; simulador bloqueado até o nó ser reiniciado |
| Fila de simulação cheia | `SIMULATION_UNAVAILABLE` (`SIMULATOR_BUSY`) |
| Timeout total ou por chamada | `SIMULATION_UNAVAILABLE` (`SIMULATION_TIMEOUT`) |
| Contrato sem perfil para seletor compartilhado | `CONTRACT_PROFILE_UNKNOWN`, nível `UNDETERMINED` |
| Codificação não canônica ou bytes extras | `NON_CANONICAL_ENCODING` / `DECODING_FAILED` (`UNDETERMINED`) ou `CALLDATA_TRAILING_BYTES` (`CAUTION`) |
| Demo pública | `SIMULATION_UNAVAILABLE` sem tentativa de conexão |
| `decimals` ausente ou inválido | Exibição em unidade mínima |

## 12. Critérios de aceite (planned)
- **AC-TX-01:** `approve(spender, MAX_UINT256)` é explicado como permissão ilimitada, sem transferência imediata.
- **AC-TX-02:** `transfer` e `approve` com o mesmo valor produzem explicações e deltas diferentes (saldo versus allowance).
- **AC-TX-03:** `setApprovalForAll(op, true)` gera `OPERATOR_ALL_APPROVAL` com nível `HIGH`.
- **AC-TX-04:** selector desconhecido retorna `UNKNOWN_FUNCTION` sem parâmetros.
- **AC-TX-05:** chain ID ≠ 31337 e endpoint externo são rejeitados.
- **AC-TX-06:** após simulação, o estado do nó é igual ao de antes (snapshot revertido).
- **AC-TX-07:** nó desligado gera `SIMULATION_UNAVAILABLE` e nenhum delta.
- **AC-TX-08:** nenhum valor passa por `float` (teste com valores acima de 2^53).
- **AC-TX-09:** spender `UNKNOWN` ou `UNAVAILABLE` gera achado próprio; nunca é exibido como reconhecido.
- **AC-TX-10:** mensagens da Lina são selecionadas por `reason_codes` (ADR-0007).
- **AC-TX-11:** cada passo de validação do design §4 tem caso válido e inválido; codificação não canônica é detectada.
- **AC-TX-12:** seletores e tópicos do catálogo conferem com vetores recalculados; `approve` em contrato sem perfil retorna semântica não confirmada.
- **AC-TX-13:** todo achado traz `rule_id`, `rule_version`, `ruleset_version`, `abi_catalog_version`, nível e evidência com fonte.
- **AC-TX-14:** em modo estático, R-TX-002, R-TX-017, R-TX-018 e R-TX-019 aparecem como `NOT_EVALUATED`; nenhuma resposta usa nível ou texto equivalente a "seguro".
- **AC-TX-15:** toda resposta informa `STATIC` ou `SIMULATED`.
- **AC-TX-16:** nó desligado, timeout, fila cheia e revert de snapshot não confirmado geram `SIMULATION_UNAVAILABLE`.
- **AC-TX-17:** o delta medido corresponde ao esperado por tipo semântico; contrato sintético divergente aciona R-TX-018 ou R-TX-019.
- **AC-TX-18:** simulações simultâneas são serializadas e a fila respeita P-TX-08.
- **AC-TX-19:** em `demo-public`, nenhuma conexão ao Anvil é tentada.
- **AC-TX-20:** `value > 0` sem calldata gera `NATIVE_TRANSFER` para EOA comprovada, `VALUE_CALL_TO_CONTRACT` para destino com perfil ou código, e `NATIVE_TARGET_UNVERIFIED` em modo estático sem perfil.

## 13. Integrações
- **Trust & Identity:** Customer/Supplier com ACL do lado de Transaction Intelligence (`RecognitionPort`). A tradução existe para não reutilizar `RECOGNIZED` na linguagem de risco: `RECOGNIZED` → `KNOWN`; `NOT_RECOGNIZED` com `CHANNEL_REVOKED` → `REVOKED`; demais `NOT_RECOGNIZED` → `UNKNOWN`; `UNABLE_TO_CONFIRM` ou erro → `UNAVAILABLE` (design §7).
- **Anvil local:** sistema externo atrás de ACL (`EvmNodePort`), que converte JSON-RPC em Value Objects do domínio e aplica a allowlist.
- **Lina:** DTO de explicação com `reason_codes` e `AnalysisMode`.
- **Incident Response:** sem integração no MVP.
