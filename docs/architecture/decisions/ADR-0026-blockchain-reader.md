# ADR-0026: Blockchain Reader — leitura on-chain normalizada e redes habilitadas
- Status: Accepted (2026-12-04, pela responsável pelo produto: opção A para as redes habilitadas). Implementação testada localmente com RPC simulado e Anvil; sem provedor configurado em produção.
- Data: 2026-12-04
- Relacionados: ADR-0005 (emenda D3 e emenda de 2026-12-04 deste ADR), ADR-0020, ADR-0021, ADR-0008, ADR-0016.

## Contexto
O ADR-0020 criou os adaptadores de leitura das redes da D3 (`evm_rpc.py`): transporte HTTPS com IP fixado, allowlist de hosts, chain ID conferido, timeout, limite de resposta, circuit breaker e no máximo uma nova tentativa. A consulta já devolvia remetente, destino, valor, nonce, status, bloco, confirmações, código do destino e eventos do catálogo.

Faltavam:
- gás e taxas;
- o cabeçalho do bloco (hash, horário, gás e número de transações);
- a conferência de consistência entre transação, receipt e bloco;
- um limite de chamadas de saída por endpoint.

Além disso, a D3 trata as cinco redes como aceitas e as ativa assim que existe um RPC configurado. A responsável pelo produto decidiu manter Ethereum, Polygon e Base habilitadas por padrão e só ativar BNB Smart Chain e Arbitrum One com autorização explícita.

## Decisão
1. **Evoluir o adaptador existente.** O Blockchain Reader é o mesmo `EndpointClient`, `NetworkReader` e `MultiChainReader` do ADR-0020, atrás da `ChainReaderPort`. Não existe um segundo cliente HTTP.
2. **Novo método de leitura.** Só `eth_getBlockByNumber(n, false)` entra na allowlist, e sempre com `false` (só hashes, nunca transações completas). Ficam fora `eth_getBlockByHash`, `eth_gasPrice` e qualquer método de escrita, assinatura ou simulação.
3. **Dados normalizados**, todos em inteiros (wei ou unidade da rede), nunca `float`:
   - da transação: `gas`, `gasPrice`, `maxFeePerGas`, `maxPriorityFeePerGas`, `type` e `blockHash`;
   - do receipt: `blockHash`, `effectiveGasPrice` e `l1Fee` (rollups OP Stack, como a Base);
   - do bloco: número, hash, timestamp, `gasUsed`, `gasLimit` e o número de transações;
   - a taxa de execução é `gasUsed × effectiveGasPrice`, só quando os dois existem. Nada é estimado.
4. **Consistência.** A resposta é descartada (`RPC_INVALID_RESPONSE`) quando:
   - o receipt aponta outro bloco, ou outro hash de bloco, que a transação;
   - o gás usado passa do limite de gás da transação;
   - o bloco tem outro número ou outro hash, não contém a transação ou tem `gasUsed > gasLimit`;
   - um campo existe, mas está fora do formato.
   Nesse caso vale a regra do ADR-0020: uma nova tentativa no secundário e, se falhar, `UNAVAILABLE`.
5. **Cabeçalho indisponível não derruba a leitura.** Uma falha transitória ou uma resposta nula de `eth_getBlockByNumber` resulta em `block: null`. A transação, o receipt, os eventos e a análise determinística seguem iguais.
6. **Limite de saída por endpoint.** Um token bucket local (30 chamadas de rajada, uma ficha a cada 100 ms) protege a cota do provedor. Ao esgotar, nenhuma chamada sai, o circuit breaker não conta falha e a consulta segue para o secundário. O limite é local ao processo (instância única), como o da API.
7. **Redes habilitadas (opção A).**
   - `EVM_RPC_ENABLED_CHAINS` lista os chain IDs que podem receber consultas. Ausente ou vazia, vale `1,137,8453`.
   - BNB Smart Chain (56) e Arbitrum One (42161) continuam aceitas pela D3 na análise estática, mas só leem quando aparecem na lista.
   - Uma rede fora da lista não recebe consulta, mesmo com RPC definido. Nenhum cliente é criado para ela. A consulta responde `UNAVAILABLE` com `RPC_NETWORK_DISABLED`, e `GET /networks` informa `read: DISABLED`.
   - As URLs das redes desabilitadas continuam validadas na inicialização. Formato inválido da lista, ou chain ID fora da D3 (inclusive 31337), impede a aplicação de subir.
8. **`GET /networks`** passa a informar `enabled` e `configured` separadamente, nunca o endpoint. A porta ganha a operação `configuration`, que só informa esses dois valores.
9. **Separação mantida.** Leitura da rede, decodificação do catálogo, risco determinístico, Lina e Sourcify continuam etapas separadas. Gás, taxas e bloco são fatos exibidos; nenhuma regra do RuleSet 1.0.0 os usa. Nada classifica uma transação como segura ou fraudulenta.

## Consequências
- A API de consulta ganha campos aditivos em `on_chain`: `tx_type`, `gas_limit`, `gas_price`, `max_fee_per_gas`, `max_priority_fee_per_gas`, `effective_gas_price`, `execution_fee`, `execution_fee_display`, `l1_fee`, `fee_unit` e `block`. Nenhum campo existente muda.
- Uma consulta confirmada faz até seis chamadas por endpoint. Com o `eth_chainId` em cache, são cinco.
- As variáveis `EVM_RPC_*` já cadastradas continuam válidas. Quem quiser BNB ou Arbitrum precisa definir `EVM_RPC_ENABLED_CHAINS` explicitamente.
- Continua valendo: a VERITY confia no provedor configurado (sem prova de consenso), e `latest_block` e confirmações podem variar entre nós de um mesmo provedor.

## Implementação
- Código: `application/chain_types.py`, `application/ports.py`, `domain/networks.py`, `infrastructure/evm_rpc.py`, `presentation/api.py`, `shared/config.py`, `main.py`, `apps/frontend/src/features/transaction-intelligence/{api.ts,OnChainLookup.tsx}`.
- Testes:
  - `tests/unit/transaction_intelligence/test_blockchain_reader.py` (redes 1, 137 e 8453, pendente, revertida, não encontrada, bloco indisponível, inconsistências, limite de saída, redes habilitadas e configuração);
  - `tests/integration/test_chain_lookup_api.py` (campos da API, análise preservada, `/networks`, Anvil real);
  - `apps/frontend/src/test/onchain_lookup.test.tsx`.

## Fora do escopo
- Leitura de saldo, allowance ou estado atual além do código do destino e dos slots do ADR-0021.
- Decodificação de eventos fora do catálogo da VERITY: eles continuam contados como logs não reconhecidos.
- Rate limit compartilhado entre instâncias.
